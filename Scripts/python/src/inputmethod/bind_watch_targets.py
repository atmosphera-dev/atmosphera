"""Filesystem observations shared by the bind scanner and watcher."""

from pathlib import Path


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
