"""Linux path watches that follow replacements and missing ancestors."""

import argparse
from collections import deque
import ctypes
import errno
import json
import os
from pathlib import Path
import select
import struct
import sys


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
MAX_SYMLINKS = 40  # Linux's path resolution limit.
CHILDREN = IN_MOVED_FROM | IN_MOVED_TO | IN_CREATE | IN_DELETE
FILE_CHANGE = CHILDREN | IN_ATTRIB | IN_CLOSE_WRITE
INVALIDATED = IN_DELETE_SELF | IN_MOVE_SELF | IN_IGNORED
INOTIFY_HEADER = struct.Struct('iIII')
LIBC = ctypes.CDLL(None, use_errno=True)


def path_stamp(path):
    try:
        info = Path(path).stat()
    except OSError:
        return None
    # The snapshot passes through QML; keep nanosecond timestamps lossless.
    return f'{info.st_dev}:{info.st_ino}:{info.st_mtime_ns}:{info.st_ctime_ns}'


def nearest_directory(path):
    for candidate in (path, *path.parents):
        if candidate.is_dir():
            return candidate
    return Path(path.anchor)


def add_edges(edges, path, mask):
    while path != path.parent:
        children = edges.setdefault(path.parent, {})
        children[path.name] = children.get(path.name, 0) | mask
        path, mask = path.parent, CHILDREN | IN_ATTRIB


def resolution_entries(path):
    """The entries whose replacement changes where the path leads: each link, and
    each folder that a ".." leaves again, since a link in its place has another parent."""
    current = Path(path.anchor)
    parts = deque(path.parts[1:])
    count = 0
    while parts:
        part = parts.popleft()
        if part == '..':
            yield current
            current = current.parent
            continue
        entry = current / part
        try:
            destination = Path(os.readlink(entry))
        except OSError:
            current = entry
            continue
        if count == MAX_SYMLINKS:
            return
        count += 1
        yield entry
        if destination.is_absolute():
            current = Path(destination.anchor)
            parts.extendleft(reversed(destination.parts[1:]))
        else:
            parts.extendleft(reversed(destination.parts))


def directory_edges(targets):
    """Watch each named path entry, including ancestors and both sides of links."""
    edges = {}
    for file in targets['files']:
        literal = Path(file).absolute()
        # Before Python 3.13, Path.resolve() refuses link loops.
        for path in (literal, *resolution_entries(literal), Path(os.path.realpath(literal))):
            add_edges(edges, path, FILE_CHANGE)
    for directory, state in targets['dirs'].items():
        if state['glob']:
            literal = Path(directory).absolute()
            for entry in resolution_entries(literal):
                add_edges(edges, entry, CHILDREN | IN_ATTRIB)
            for path in (literal, literal.resolve()):
                add_edges(edges, path, CHILDREN)
                edges.setdefault(path, {})[''] = CHILDREN
    return edges


def install_watches(targets):
    fd = LIBC.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
    if fd < 0:
        raise OSError(ctypes.get_errno(), 'cannot initialize inotify')
    dirs = {}
    try:
        edges = directory_edges(targets)
        # Subscribe parent-first: a directory appearing during installation
        # either gets its own watch or leaves a creation event on its parent.
        for directory in sorted(edges, key=lambda path: len(path.parts)):
            wd = LIBC.inotify_add_watch(fd, os.fsencode(directory),
                                        FILE_CHANGE | INVALIDATED | IN_ONLYDIR)
            if wd < 0:
                error = ctypes.get_errno()
                if error in (errno.ENOENT, errno.ENOTDIR, errno.EACCES, errno.ELOOP, errno.ENAMETOOLONG):
                    continue
                raise OSError(error, os.strerror(error), str(directory))
            names = dirs.setdefault(wd, {})
            for name, mask in edges[directory].items():
                names[name] = names.get(name, 0) | mask
    except BaseException:
        os.close(fd)
        raise
    return fd, dirs


def replace_watches(poll, fd, targets):
    new_fd, dirs = install_watches(targets)
    poll.register(new_fd, select.POLLIN)
    if fd is not None:
        poll.unregister(fd)
        os.close(fd)
    return new_fd, dirs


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


def send(event):
    print(json.dumps({'event': event}), flush=True)


def watch_files(paths):
    poll = select.poll()
    poll.register(0, select.POLLIN | select.POLLHUP)
    targets = {'files': dict.fromkeys(paths), 'dirs': {}}
    fd, dirs = replace_watches(poll, None, targets)
    try:
        send('ready')
        while True:
            ready = dict(poll.poll())
            if 0 in ready and not os.read(0, 65536):
                return
            if fd in ready and relevant_event(os.read(fd, 65536), dirs):
                fd, dirs = replace_watches(poll, fd, targets)
                send('changed')
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='+')
    args = parser.parse_args()
    try:
        watch_files(args.paths)
    except (OSError, ValueError) as error:
        print(f'path-watch: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
