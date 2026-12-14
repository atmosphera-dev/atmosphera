#!/usr/bin/env python3
"""Watch effective bind inputs without running an inventory on a clock."""

import argparse
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import select
import socket
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from path_watch import path_stamp, relevant_event, replace_watches, send


DEBOUNCE_SECONDS = 0.05


def snapshot_changed(targets):
    return (any(path_stamp(path) != stamp for path, stamp in targets['files'].items())
            or any(path_stamp(path) != state['stamp'] for path, state in targets['dirs'].items()))


def hypr_event_socket():
    signature = os.environ['HYPRLAND_INSTANCE_SIGNATURE']
    directory = Path(os.environ.get('XDG_RUNTIME_DIR', '')) / 'hypr' / signature
    if not directory.is_dir():
        directory = Path('/tmp/hypr') / signature
    return directory / '.socket2.sock'


def watch(hypr):
    poll = select.poll()
    poll.register(0, select.POLLIN | select.POLLHUP)
    stdin = b''
    hypr_events = b''
    deadline = None
    fd = None
    with ExitStack() as stack:
        if hypr:
            events = stack.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM))
            events.settimeout(3)
            events.connect(os.fspath(hypr_event_socket()))
            poll.register(events, select.POLLIN | select.POLLHUP)
        send('ready')
        try:
            while True:
                timeout = None if deadline is None else max(0, math.ceil((deadline - time.monotonic()) * 1000))
                ready = dict(poll.poll(timeout))
                if fd in ready and relevant_event(os.read(fd, 65536), dirs):
                    deadline = time.monotonic() + DEBOUNCE_SECONDS
                if 0 in ready:
                    data = os.read(0, 65536)
                    if not data:
                        return
                    *lines, stdin = (stdin + data).split(b'\n')
                    for line in lines:
                        targets = json.loads(line)
                        fd, dirs = replace_watches(poll, fd, targets)
                        send('watching')
                        # Compare after installation to close the scan-to-watch race.
                        if snapshot_changed(targets):
                            deadline = time.monotonic() + DEBOUNCE_SECONDS
                if hypr and events.fileno() in ready:
                    data = events.recv(65536)
                    if not data:
                        raise ConnectionError('Hyprland event socket closed')
                    *lines, hypr_events = (hypr_events + data).split(b'\n')
                    if any(line.partition(b'>>')[0] == b'configreloaded' for line in lines):
                        deadline = time.monotonic() + DEBOUNCE_SECONDS
                if deadline is not None and time.monotonic() >= deadline:
                    deadline = None
                    send('changed')
        finally:
            if fd is not None:
                os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hypr', action='store_true')
    args = parser.parse_args()
    try:
        watch(args.hypr)
    except (OSError, ValueError, KeyError) as error:
        print(f'watch-binds: {error}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
