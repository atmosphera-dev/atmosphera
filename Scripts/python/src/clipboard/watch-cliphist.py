#!/usr/bin/env python3
"""Notify the owner about cliphist database writes and replacements."""

import ctypes
import errno
import os
from pathlib import Path
import selectors
import struct
import subprocess
import sys


IN_MODIFY = 0x00000002
IN_MOVED_FROM = 0x00000040
IN_MOVED_TO = 0x00000080
IN_CREATE = 0x00000100
IN_DELETE = 0x00000200
IN_DELETE_SELF = 0x00000400
IN_MOVE_SELF = 0x00000800
IN_Q_OVERFLOW = 0x00004000
IN_IGNORED = 0x00008000
IN_ONLYDIR = 0x01000000
TOPOLOGY = IN_DELETE_SELF | IN_MOVE_SELF | IN_Q_OVERFLOW | IN_IGNORED
MASK = IN_MODIFY | IN_MOVED_FROM | IN_MOVED_TO | IN_CREATE | IN_DELETE | TOPOLOGY
EVENT = struct.Struct("=iIII")


def resolve_db_path(environment, version_output=""):
    for line in version_output.splitlines():
        key, _, value = line.partition("\t")
        if key == "db-path" and value:
            return Path(value)
    if environment.get("CLIPHIST_DB_PATH"):
        return Path(environment["CLIPHIST_DB_PATH"])
    cache = environment.get("XDG_CACHE_HOME") or Path(environment["HOME"]) / ".cache"
    return Path(cache) / "cliphist" / "db"


def cliphist_version():
    """The options cliphist works with, its config file included. It prints them to stderr."""
    try:
        result = subprocess.run(["cliphist", "version"], capture_output=True,
                                text=True, timeout=5, check=False)
        return f"{result.stdout}\n{result.stderr}" if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def watch_parent(libc, fd, path):
    directory, name = path.parent, path.name
    while True:
        wd = libc.inotify_add_watch(fd, os.fsencode(directory), MASK | IN_ONLYDIR)
        if wd >= 0:
            return directory, name
        failure = ctypes.get_errno()
        if failure not in (errno.ENOENT, errno.ENOTDIR) or directory == directory.parent:
            raise OSError(failure, os.strerror(failure), directory)
        directory, name = directory.parent, directory.name


def changes(data, watched_name, watching_parent):
    changed = rebuild = False
    offset = 0
    while offset < len(data):
        _, mask, _, length = EVENT.unpack_from(data, offset)
        offset += EVENT.size
        name = data[offset:offset + length].split(b"\x00", 1)[0]
        offset += length
        if mask & TOPOLOGY or (name == watched_name and not watching_parent):
            rebuild = True
        if name == watched_name:
            changed = True
    return changed or rebuild, rebuild


def monitor(path, owner, notify):
    libc = ctypes.CDLL(None, use_errno=True)
    path = Path(os.path.abspath(path))
    while True:
        fd = libc.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
        if fd < 0:
            failure = ctypes.get_errno()
            raise OSError(failure, os.strerror(failure))
        try:
            directory, name = watch_parent(libc, fd, path)
            watching_parent = directory == path.parent
            if not watching_parent and (directory / name).is_dir():
                continue  # The missing directory appeared before the watch was armed.
            with selectors.DefaultSelector() as selector:
                selector.register(owner, selectors.EVENT_READ)
                selector.register(fd, selectors.EVENT_READ)
                # Seed/reconcile after arming so a write in the setup gap
                # cannot leave the consumer on an old listing.
                notify()
                rebuild = False
                while not rebuild:
                    ready = selector.select()
                    if any(key.fd == owner for key, _ in ready):
                        return
                    changed, rebuild = changes(os.read(fd, 65536), os.fsencode(name), watching_parent)
                    if changed and not rebuild:
                        notify()
        finally:
            os.close(fd)


def main():
    path = resolve_db_path(os.environ, cliphist_version())
    monitor(path, sys.stdin.fileno(), lambda: print("changed", flush=True))


if __name__ == "__main__":
    main()
