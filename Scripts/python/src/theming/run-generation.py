#!/usr/bin/env python3
"""Run one theme generation, and leave nothing of it running when it is called off.

usage: run-generation.py [--relay-input] COMMAND [ARGUMENT...]

The command gets a process group of its own. The shell keeps this script's stdin
open for as long as it wants the generation. When stdin closes, or SIGTERM or
SIGINT arrives, the whole group ends, and only then this script does. So once it
is gone, nothing of this generation can write over the next one.

A generation that ends by itself keeps what its hooks left running on purpose,
such as a restarted notification daemon.

With --relay-input the command reads what the shell writes, otherwise nothing.
Exits like the command, or with 143 when it was called off.
"""

import ctypes
import os
import select
import signal
import subprocess
import sys
import time

CALLED_OFF = 143
# How long the group may take to end by itself before it is killed, in seconds.
GRACE = 2


def adopt_orphans():
    """Become the parent of descendants whose own parent ended, to see them end too."""
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(36, 1, 0, 0, 0) != 0:  # PR_SET_CHILD_SUBREAPER
        raise OSError(ctypes.get_errno(), 'Could not adopt orphans')


def reap(command):
    """Collect every child that has ended. Returns the command's exit code if it is one of them."""
    code = None
    while True:
        try:
            pid, status = os.waitpid(-1, os.WNOHANG)
        except ChildProcessError:
            return code
        if not pid:
            return code
        if pid == command:
            code = os.waitstatus_to_exitcode(status)
            code = 128 - code if code < 0 else code


def signal_group(group, number):
    """Send a signal to a process group. False once nobody is left in it."""
    try:
        os.killpg(group, number)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass  # Someone is left, but belongs to another user.
    return True


def end_group(group):
    for number in (signal.SIGTERM, signal.SIGKILL):
        signal_group(group, number)
        deadline = time.monotonic() + GRACE
        while time.monotonic() < deadline:
            reap(group)
            if not signal_group(group, 0):
                return
            time.sleep(.01)
    print('A theme hook could not be ended', file=sys.stderr)


def run(command, relay_input):
    adopt_orphans()
    woken, wake = os.pipe()
    os.set_blocking(wake, False)
    signal.set_wakeup_fd(wake)
    for number in (signal.SIGCHLD, signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: None)
    process = subprocess.Popen(command, stdin=subprocess.PIPE if relay_input else subprocess.DEVNULL,
                               start_new_session=True)
    target = None
    if relay_input:
        target = process.stdin.fileno()
        os.set_blocking(target, False)
    unsent = b''
    while True:
        ready, writable, _ = select.select([0, woken], [target] if unsent else [], [])
        signals = os.read(woken, 4096) if woken in ready else b''
        data = os.read(0, 65536) if 0 in ready else None
        if data == b'' or signal.SIGTERM in signals or signal.SIGINT in signals:
            end_group(process.pid)
            return CALLED_OFF
        code = reap(process.pid)
        if code is not None:
            return code
        if data and target is not None:
            unsent += data
        if writable:
            try:
                unsent = unsent[os.write(target, unsent):]
            except BrokenPipeError:
                target, unsent = None, b''


def main():
    arguments = sys.argv[1:]
    relay_input = arguments[:1] == ['--relay-input']
    command = arguments[relay_input:]
    if not command:
        print('usage: run-generation.py [--relay-input] COMMAND [ARGUMENT...]', file=sys.stderr)
        return 2
    return run(command, relay_input)


if __name__ == '__main__':
    sys.exit(main())
