#!/usr/bin/env python3
"""Run one command in its own session, so it ends together with what it started.

usage: command-group.py MODE COMMAND [ARGUMENT...]

  end     When the command is stopped, or ends by itself, everything left in its
          session is ended too. For commands that are kept running.
  leave   As end, but a command that ends by itself may leave jobs running.
  finish  Never stopped: it runs to its end, even if the caller goes away.

The caller stops a command with SIGTERM or by closing stdin, which must stay open
until then. The command itself reads /dev/null. In finish mode stdin is the
command's. The exit code is the command's, or 128 plus the signal that ended it.
"""
import ctypes
import os
from pathlib import Path
import select
import signal
import sys
import time

GRACE_SECONDS = 2
KILL_SECONDS = 5
STOP_SIGNALS = {signal.SIGTERM, signal.SIGINT, signal.SIGHUP}
# Python ignores these two. A command must get the defaults back.
DEFAULT_SIGNALS = {signal.SIGPIPE, signal.SIGXFSZ, signal.SIGCHLD} | STOP_SIGNALS


def spawn(command, own_stdin):
    """Start the command as the leader of a new session. Returns its pid, or None."""
    actions = [] if own_stdin else [(os.POSIX_SPAWN_OPEN, 0, os.devnull, os.O_RDONLY, 0)]
    try:
        return os.posix_spawnp(command[0], command, os.environ, file_actions=actions, setsid=True,
                               setsigmask=(), setsigdef=DEFAULT_SIGNALS)
    except OSError as error:
        print(f"{command[0]}: {error.strerror}", file=sys.stderr)
        return None


def exit_code(status):
    code = os.waitstatus_to_exitcode(status)
    return code if code >= 0 else 128 - code


def adopt_orphans():
    # What the command's children leave behind becomes ours, not init's.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
        raise OSError(ctypes.get_errno(), "Could not own the command's children")


def ended(pid):
    """Whether our child has ended. It stays unreaped, so its pid and group stay its own."""
    return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None


def other_children(leader):
    return [int(pid) for pid in Path(f"/proc/self/task/{os.getpid()}/children").read_text().split() if int(pid) != leader]


def reap_orphans(leader):
    for pid in other_children(leader):
        os.waitpid(pid, os.WNOHANG)


def session(pid):
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[3])
    except (FileNotFoundError, ProcessLookupError):
        return None


def retire(leader, wake):
    """End the command's session: ask first, then kill. A process that made its own session is not in it."""
    for number, seconds in ((signal.SIGTERM, GRACE_SECONDS), (signal.SIGKILL, KILL_SECONDS)):
        deadline = time.monotonic() + seconds
        asked = set()
        try:
            os.killpg(leader, number)
        except ProcessLookupError:
            pass
        while True:
            # Ask this before listing: the jobs of a leader that has ended are
            # already our children, those of one that ends later are not yet.
            leader_ended = ended(leader)
            reap_orphans(leader)
            # A job can have a group of its own, as `timeout` does. It becomes
            # our child when its parent ends, and is then ended by its pid.
            orphans = {pid for pid in other_children(leader) if session(pid) == leader}
            for pid in orphans - asked:
                os.kill(pid, number)
            asked = orphans  # A reaped pid can be given to another process.
            if leader_ended and not orphans:
                return
            if time.monotonic() >= deadline:
                break
            select.select([wake], [], [], .02)
            drain(wake)


def drain(wake):
    try:
        while os.read(wake, 512):
            pass
    except BlockingIOError:
        pass


def supervise(mode, command):
    """Run the command until it ends or is stopped. Returns the exit code."""
    wake, waker = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
    stopping = False

    def stop(_number, _frame):
        nonlocal stopping
        stopping = True

    signal.set_wakeup_fd(waker, warn_on_full_buffer=False)
    signal.signal(signal.SIGCHLD, lambda *_: None)
    for number in STOP_SIGNALS:
        signal.signal(number, stop)
    signal.pthread_sigmask(signal.SIG_SETMASK, ())
    if stopping:
        return 128 + signal.SIGTERM
    adopt_orphans()
    leader = spawn(command, own_stdin=False)
    if leader is None:
        return 127
    while not stopping and not ended(leader):
        reap_orphans(leader)
        readable, _, _ = select.select([0, wake], [], [])
        if wake in readable:
            drain(wake)
        if 0 in readable and not os.read(0, 4096):
            stopping = True
    if stopping or mode == "end":
        retire(leader, wake)
    pid, status = os.waitpid(leader, os.WNOHANG)
    return exit_code(status) if pid else 128 + signal.SIGKILL


def wait_for(child, forward):
    """Wait for the child as the process the caller knows. Its death by SIGKILL doesn't reach the child."""
    for fd in (0, 1, 2):
        os.close(fd)
    while True:
        number = signal.sigwait(STOP_SIGNALS | {signal.SIGCHLD})
        if number != signal.SIGCHLD:
            if forward:
                os.kill(child, signal.SIGTERM)
            continue
        pid, status = os.waitpid(child, os.WNOHANG)
        if pid:
            return exit_code(status)


def main(arguments):
    if len(arguments) < 2 or arguments[0] not in ("end", "leave", "finish"):
        print(__doc__, file=sys.stderr)
        return 2
    mode, command = arguments[0], arguments[1:]
    signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS | {signal.SIGCHLD})
    if mode == "finish":
        child = spawn(command, own_stdin=True)
        return 127 if child is None else wait_for(child, forward=False)
    # The caller's object kills its direct child without a warning. The process
    # that cleans up is therefore another one; it sees stdin close.
    child = os.fork()
    if child == 0:
        os._exit(supervise(mode, command))
    return wait_for(child, forward=True)


if __name__ == "__main__":
    os._exit(main(sys.argv[1:]))
