#!/usr/bin/env python3
"""Watch effective bind inputs without running an inventory on a clock."""

import argparse
from contextlib import ExitStack
import ctypes
import errno
import json
import math
import os
from pathlib import Path
import select
import socket
import struct
import sys
import time

from bind_watch_targets import path_stamp


IN_ATTRIB = 0x0004
IN_CLOSE_WRITE = 0x0008
IN_MOVED_FROM = 0x0040
IN_MOVED_TO = 0x0080
IN_CREATE = 0x0100
IN_DELETE = 0x0200
IN_DELETE_SELF = 0x0400
IN_MOVE_SELF = 0x0800
IN_Q_OVERFLOW = 0x4000
IN_IGNORED = 0x8000
IN_ONLYDIR = 0x01000000
CHILDREN = IN_MOVED_FROM | IN_MOVED_TO | IN_CREATE | IN_DELETE
FILE_CHANGE = CHILDREN | IN_ATTRIB | IN_CLOSE_WRITE
INVALIDATED = IN_DELETE_SELF | IN_MOVE_SELF | IN_IGNORED
INOTIFY_HEADER = struct.Struct('iIII')
DEBOUNCE_SECONDS = 0.05
LIBC = ctypes.CDLL(None, use_errno=True)


def add_edges(edges, path, mask):
    while path != path.parent:
        children = edges.setdefault(path.parent, {})
        children[path.name] = children.get(path.name, 0) | mask
        path, mask = path.parent, CHILDREN


def directory_edges(targets):
    """Watch each named path entry, including ancestors and both sides of links."""
    edges = {}
    for file in targets['files']:
        add_edges(edges, Path(file), FILE_CHANGE)
    for directory, state in targets['dirs'].items():
        if state['glob']:
            for path in (Path(directory), Path(directory).resolve()):
                add_edges(edges, path, CHILDREN)
                edges.setdefault(path, {})[''] = CHILDREN
    return edges


def install_watches(targets):
    fd = LIBC.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
    if fd < 0:
        raise OSError(ctypes.get_errno(), 'cannot initialize inotify')
    dirs = {}
    try:
        for directory, children in directory_edges(targets).items():
            wd = LIBC.inotify_add_watch(fd, os.fsencode(directory),
                                        FILE_CHANGE | INVALIDATED | IN_ONLYDIR)
            if wd < 0:
                error = ctypes.get_errno()
                if error in (errno.ENOENT, errno.ENOTDIR, errno.EACCES):
                    continue
                raise OSError(error, os.strerror(error), str(directory))
            names = dirs.setdefault(wd, {})
            for name, mask in children.items():
                names[name] = names.get(name, 0) | mask
    except BaseException:
        os.close(fd)
        raise
    return fd, dirs


def snapshot_changed(targets):
    return (any(path_stamp(path) != stamp for path, stamp in targets['files'].items())
            or any(path_stamp(path) != state['stamp'] for path, state in targets['dirs'].items()))


def relevant_event(data, dirs):
    offset = 0
    while offset < len(data):
        wd, mask, _, name_size = INOTIFY_HEADER.unpack_from(data, offset)
        offset += INOTIFY_HEADER.size
        name = os.fsdecode(data[offset:offset + name_size].split(b'\0', 1)[0])
        offset += name_size
        if mask & (INVALIDATED | IN_Q_OVERFLOW):
            return True
        children = dirs.get(wd, {})
        if name and mask & (children.get(name, 0) | children.get('', 0)):
            return True
    return False


def hypr_event_socket():
    signature = os.environ['HYPRLAND_INSTANCE_SIGNATURE']
    directory = Path(os.environ.get('XDG_RUNTIME_DIR', '')) / 'hypr' / signature
    if not directory.is_dir():
        directory = Path('/tmp/hypr') / signature
    return directory / '.socket2.sock'


def send(event):
    print(json.dumps({'event': event}), flush=True)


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
                for source, _ in poll.poll(timeout):
                    if source == 0:
                        data = os.read(0, 65536)
                        if not data:
                            return
                        *lines, stdin = (stdin + data).split(b'\n')
                        for line in lines:
                            targets = json.loads(line)
                            new_fd, dirs = install_watches(targets)
                            if fd is not None:
                                poll.unregister(fd)
                                os.close(fd)
                            fd = new_fd
                            poll.register(fd, select.POLLIN)
                            send('watching')
                            # Install first, then compare with the scanner's
                            # pre-read observations to close the handoff race.
                            if snapshot_changed(targets):
                                deadline = time.monotonic() + DEBOUNCE_SECONDS
                    elif source == fd:
                        if relevant_event(os.read(fd, 65536), dirs):
                            deadline = time.monotonic() + DEBOUNCE_SECONDS
                    elif hypr and source == events.fileno():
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
