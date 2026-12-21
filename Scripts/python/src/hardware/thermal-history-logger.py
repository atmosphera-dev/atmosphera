#!/usr/bin/env python3
"""Append thermal history lines from stdin with per-file fdatasync and self-trimming.

Never invokes sync() or syncfs(): durability flushes are scoped strictly to the
open thermal-history log descriptor via os.fdatasync(fd).
"""

import argparse
import errno
import os
from pathlib import Path
import signal
import sys
import tempfile


DEFAULT_MAX_BYTES = 5 * 1024 * 1024   # 5 MiB trim trigger
DEFAULT_KEEP_BYTES = 4 * 1024 * 1024  # 4 MiB retained after trim
DEFAULT_CHECK_EVERY = 100


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    written = 0
    total = len(data)
    while written < total:
        try:
            n = os.write(fd, view[written:])
        except InterruptedError:
            continue
        if n == 0:
            raise OSError(errno.EIO, "short write returned 0 bytes")
        written += n


def _fdatasync_fd(fd: int) -> None:
    try:
        os.fdatasync(fd)
    except OSError as err:
        # Ignore filesystems/descriptors that do not support fdatasync.
        if err.errno not in (errno.EINVAL, errno.EROFS, errno.EOPNOTSUPP):
            raise


def _open_append(path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_CLOEXEC", 0)
    return os.open(os.fspath(path), flags, 0o644)


def _same_file(fd: int, path: Path) -> bool:
    try:
        fd_st = os.fstat(fd)
        path_st = os.stat(os.fspath(path))
    except FileNotFoundError:
        return False
    return fd_st.st_dev == path_st.st_dev and fd_st.st_ino == path_st.st_ino


def _trim_log(path: Path, keep_bytes: int) -> None:
    with open(path, "rb") as src:
        src.seek(0, os.SEEK_END)
        size = src.tell()
        if size <= keep_bytes:
            return
        src.seek(size - keep_bytes)
        tail = src.read(keep_bytes)

    # Drop a partial leading line if we cut mid-line and another line follows.
    first_nl = tail.find(b"\n")
    if first_nl != -1 and first_nl + 1 < len(tail):
        tail = tail[first_nl + 1 :]

    tmp_path: str | None = None
    try:
        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=os.fspath(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
        )
        try:
            os.fchmod(tmp_fd, 0o644)
            _write_all(tmp_fd, tail)
            _fdatasync_fd(tmp_fd)
        finally:
            os.close(tmp_fd)
        os.replace(tmp_path, os.fspath(path))
        tmp_path = None
    finally:
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def run_logger(
    log_path: Path,
    max_bytes: int = DEFAULT_MAX_BYTES,
    keep_bytes: int = DEFAULT_KEEP_BYTES,
    check_every: int = DEFAULT_CHECK_EVERY,
) -> int:
    if max_bytes <= 0 or keep_bytes <= 0 or keep_bytes > max_bytes:
        raise ValueError("keep_bytes must be positive and <= max_bytes")
    if check_every <= 0:
        raise ValueError("check_every must be positive")

    stop = False

    def _handle_stop(_signum, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    fd: int | None = None
    count = 0
    stdin = sys.stdin.buffer
    try:
        while not stop:
            try:
                raw = stdin.readline()
            except InterruptedError:
                if stop:
                    break
                continue
            if not raw:
                break
            if not raw.endswith(b"\n"):
                raw += b"\n"

            if fd is None or not _same_file(fd, log_path):
                if fd is not None:
                    os.close(fd)
                    fd = None
                fd = _open_append(log_path)

            _write_all(fd, raw)
            _fdatasync_fd(fd)

            count += 1
            if count % check_every == 0:
                if os.fstat(fd).st_size > max_bytes:
                    os.close(fd)
                    fd = None
                    _trim_log(log_path, keep_bytes)
                    fd = _open_append(log_path)
    finally:
        if fd is not None:
            os.close(fd)

    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log_path", type=Path, help="Destination thermal history log file")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument("--keep-bytes", type=int, default=DEFAULT_KEEP_BYTES)
    parser.add_argument("--check-every", type=int, default=DEFAULT_CHECK_EVERY)
    args = parser.parse_args(argv)
    return run_logger(
        args.log_path,
        max_bytes=args.max_bytes,
        keep_bytes=args.keep_bytes,
        check_every=args.check_every,
    )


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        sys.exit(f"thermal-history-logger: {error}")
