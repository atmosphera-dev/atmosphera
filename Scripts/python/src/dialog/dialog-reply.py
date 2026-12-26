#!/usr/bin/env python3
"""Write a dialog's reply to its caller's pipe, waiting a limited time for a reader.

Arguments: the reply, the path, and "pipe-only" for a reply that nobody gave: that
one leaves anything but a pipe as it is. A caller that gave up never reads, so the wait
for one is limited. Opening without blocking works only while there is a reader:
the last try either starts the reply or finds nobody. A started reply is always
written whole, as a cut one would look like a complete answer.
"""

import errno
import os
import stat
import sys
import time

WAIT_SECONDS = 5
RETRY_SECONDS = 0.05


def open_target(path):
    return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NONBLOCK, 0o666)


def open_pipe(path):
    """As open_target(), or None when there is no pipe. The path can change at any time,
    so what is checked is what gets opened: O_PATH holds it without opening it yet."""
    try:
        found = os.open(path, os.O_PATH)
    except FileNotFoundError:
        return None
    try:
        if not stat.S_ISFIFO(os.fstat(found).st_mode):
            return None
        return os.open(f"/proc/self/fd/{found}", os.O_WRONLY | os.O_NONBLOCK)
    finally:
        os.close(found)


def open_for_reader(path, seconds, open_path=open_target):
    """A descriptor to write to, or None when nobody read the pipe in time."""
    deadline = time.monotonic() + seconds
    while True:
        expired = time.monotonic() >= deadline
        try:
            descriptor = open_path(path)
        except OSError as error:
            if error.errno != errno.ENXIO:
                raise
        else:
            if descriptor is None:
                return None
            os.set_blocking(descriptor, True)
            return descriptor
        if expired:
            return None
        time.sleep(RETRY_SECONDS)


def send_reply(text, path, seconds=WAIT_SECONDS, pipe_only=False):
    """Whether the whole reply was written."""
    descriptor = open_for_reader(path, seconds, open_pipe if pipe_only else open_target)
    if descriptor is None:
        return False
    try:
        with open(descriptor, "wb") as pipe:
            pipe.write(os.fsencode(text))
    except BrokenPipeError:
        return False
    return True


if __name__ == "__main__":
    sys.exit(0 if send_reply(sys.argv[1], sys.argv[2], pipe_only=sys.argv[3:] == ["pipe-only"]) else 1)
