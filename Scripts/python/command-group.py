#!/usr/bin/env python3
"""Run one command in its own session, so it ends together with what it started.

usage: command-group.py MODE COMMAND [ARGUMENT...]

  end     When the command is stopped, or ends by itself, everything left in its
          session is ended too. For commands that are kept running.
  leave   As end, but a command that ends by itself may leave jobs running.
  relay   As leave, and the command reads what the caller writes.
  finish  Never stopped: it runs to its end, even if the caller goes away.

The caller stops a command with SIGTERM or by closing stdin, which must stay open
until then. Only once nothing of the command is left, this program ends too. The
command itself reads /dev/null, except in relay mode. In finish mode stdin is the
command's. The exit code is the command's, or 128 plus the signal that ended it.
A stopped command that ends by any signal counts as ended by SIGTERM.
"""
import ctypes
import os
import select
import signal
import sys
import time

GRACE_SECONDS = 2
KILL_SECONDS = 5
STOP_SIGNALS = {signal.SIGTERM, signal.SIGINT, signal.SIGHUP}
# Python ignores these two. A command must get the defaults back.
DEFAULT_SIGNALS = {signal.SIGPIPE, signal.SIGXFSZ, signal.SIGCHLD} | STOP_SIGNALS


def spawn(command, stdin):
    """Start the command as the leader of a new session, reading stdin. Returns its pid, or None."""
    actions = [(os.POSIX_SPAWN_DUP2, stdin, 0)] if stdin else []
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


# Not pathlib: importing it would take as long as the rest of the start.
# Bytes, as a process name can be cut in the middle of a character.
def read(path):
    with open(path, "rb") as file:
        return file.read()


def other_children(leader):
    return [int(pid) for pid in read(f"/proc/self/task/{os.getpid()}/children").split() if int(pid) != leader]


def reap_orphans(leader):
    for pid in other_children(leader):
        os.waitpid(pid, os.WNOHANG)


def state_and_session(pid):
    """What /proc says about a process: its state letter and its session.

    None twice if that can't be read. The process is gone then, or none of ours:
    whatever else runs must not keep a command from being ended.
    """
    try:
        # The name before the last ")" can hold anything.
        fields = read(f"/proc/{pid}/stat").rsplit(b")", 1)[1].split()
        return fields[0], int(fields[3])
    except (OSError, IndexError, ValueError):
        return None, None


def running_members(leader):
    """The other running processes of the leader's session, whoever their parent is now."""
    found = set()
    for name in os.listdir("/proc"):
        if name.isdigit() and int(name) != leader:
            state, session = state_and_session(name)
            if session == leader and state not in b"ZX":
                found.add(int(name))
    return found


def adopted_members(leader):
    """Our own children in the leader's session, also ended ones: those can have left us theirs since."""
    return {pid for pid in other_children(leader) if state_and_session(pid)[1] == leader}


def send(leader, pid, number):
    """Signal one process of the session. The handle keeps the signal from another one that gets its pid."""
    try:
        handle = os.pidfd_open(pid)
    except OSError:
        return
    try:
        if state_and_session(pid)[1] == leader:
            signal.pidfd_send_signal(handle, number)
    except OSError:
        pass  # It has ended, or belongs to another user.
    finally:
        os.close(handle)


def retire(leader, wake):
    """End the command's session: ask first, then kill. A process that made its own session is not in it."""
    for number, seconds in ((signal.SIGTERM, GRACE_SECONDS), (signal.SIGKILL, KILL_SECONDS)):
        deadline = time.monotonic() + seconds
        asked = set()
        try:
            os.killpg(leader, number)
        except (ProcessLookupError, PermissionError):
            pass
        while True:
            # Ask this before listing: the jobs of a leader that has ended are
            # already our children, those of one that ends later are not yet.
            leader_ended = ended(leader)
            reap_orphans(leader)
            # A job can have a group of its own, as `timeout` does, and a parent
            # that left the session and goes on. Our children come last: a job
            # whose parent ended during the search is one of them by now.
            members = running_members(leader) | adopted_members(leader)
            for pid in members - asked:
                send(leader, pid, number)
            asked = members  # A reaped pid can be given to another process.
            if leader_ended and not members:
                return
            if time.monotonic() >= deadline:
                break
            select.select([wake], [], [], .02)
            drain(wake)
    print("Part of a command could not be ended", file=sys.stderr)


def drain(wake):
    try:
        while os.read(wake, 512):
            pass
    except BlockingIOError:
        pass


class Relay:
    """Passes on what the caller writes, as fast as the command reads it."""

    def __init__(self):
        self.source, self.target = os.pipe2(os.O_CLOEXEC)
        os.set_blocking(self.target, False)
        self.unsent = b""

    def started(self):
        os.close(self.source)

    def waiting(self):
        return [self.target] if self.unsent else []

    def add(self, data):
        if self.target is not None:
            self.unsent += data

    def write(self):
        try:
            self.unsent = self.unsent[os.write(self.target, self.unsent):]
        except BrokenPipeError:  # The command doesn't read any more.
            os.close(self.target)
            self.target, self.unsent = None, b""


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
    relay = Relay() if mode == "relay" else None
    leader = spawn(command, relay.source if relay else os.open(os.devnull, os.O_RDONLY))
    if leader is None:
        return 127
    if relay:
        relay.started()
    while not stopping and not ended(leader):
        reap_orphans(leader)
        readable, writable, _ = select.select([0, wake], relay.waiting() if relay else [], [])
        if wake in readable:
            drain(wake)
        if 0 in readable:
            data = os.read(0, 65536)
            stopping = stopping or not data
            if relay:
                relay.add(data)
        if writable:
            relay.write()
    if stopping or mode == "end":
        retire(leader, wake)
    pid, status = os.waitpid(leader, os.WNOHANG)
    if stopping and (not pid or os.WIFSIGNALED(status)):
        return 128 + signal.SIGTERM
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
    if len(arguments) < 2 or arguments[0] not in ("end", "leave", "relay", "finish"):
        print(__doc__, file=sys.stderr)
        return 2
    mode, command = arguments[0], arguments[1:]
    signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS | {signal.SIGCHLD})
    if mode == "finish":
        child = spawn(command, stdin=0)
        return 127 if child is None else wait_for(child, forward=False)
    # The caller's object kills its direct child without a warning. The process
    # that cleans up is therefore another one; it sees stdin close.
    child = os.fork()
    if child == 0:
        os._exit(supervise(mode, command))
    return wait_for(child, forward=True)


if __name__ == "__main__":
    os._exit(main(sys.argv[1:]))
