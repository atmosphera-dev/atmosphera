#!/usr/bin/env python3
"""Write a dialog's reply to its caller's pipe, waiting a limited time for a reader.

Arguments: the reply and the path. A caller that gave up never reads, so the wait
for one is limited. Opening without blocking works only while there is a reader:
the last try either starts the reply or finds nobody. A started reply is always
written whole, as a cut one would look like a complete answer.
"""

import errno
import os
import sys
import time

WAIT_SECONDS = 5
RETRY_SECONDS = 0.05


def open_for_reader(path, seconds):
    """A descriptor to write to, or None when nobody read the pipe in time."""
    deadline = time.monotonic() + seconds
    while True:
        expired = time.monotonic() >= deadline
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NONBLOCK, 0o666)
        except OSError as error:
            if error.errno != errno.ENXIO:
                raise
        else:
            os.set_blocking(descriptor, True)
            return descriptor
        if expired:
            return None
        time.sleep(RETRY_SECONDS)


def send_reply(text, path, seconds=WAIT_SECONDS):
    """Whether the whole reply was written."""
    descriptor = open_for_reader(path, seconds)
    if descriptor is None:
        return False
    try:
        with open(descriptor, "wb") as pipe:
            pipe.write(os.fsencode(text))
    except BrokenPipeError:
        return False
    return True


if __name__ == "__main__":
    sys.exit(0 if send_reply(sys.argv[1], sys.argv[2]) else 1)
