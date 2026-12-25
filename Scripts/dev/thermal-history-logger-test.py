#!/usr/bin/env python3
"""Regression tests for HardwareHealthService thermal history logging."""

import importlib.util
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from unittest import mock


REPO_ROOT = Path(__file__).resolve().parents[2]
LOGGER = REPO_ROOT / "Scripts/python/src/hardware/thermal-history-logger.py"
SERVICE_QML = REPO_ROOT / "Services/Hardware/HardwareHealthService.qml"


def test_qml_has_no_syncfs_or_shell_sync():
    text = SERVICE_QML.read_text(encoding="utf-8")
    assert "sync -f" not in text, "HardwareHealthService.qml must not call sync -f (syncfs)"
    assert "|| sync" not in text, "HardwareHealthService.qml must not fall back to global sync"
    assert "thermal-history-logger.py" in text, "HardwareHealthService.qml must invoke thermal-history-logger.py"


def test_append_and_reopen_after_unlink():
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "nested" / "thermal-history.log"
        proc = subprocess.Popen(
            [sys.executable, "-B", str(LOGGER), str(log)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            assert proc.stdin is not None
            proc.stdin.write(b"2026-12-21T00:00:00.000Z pkg=45 hottest=48 fan=1200 load=1.0 ac=1 bat=100\n")
            proc.stdin.flush()

            deadline = time.monotonic() + 5.0
            while not log.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert log.read_text(encoding="utf-8").count("\n") == 1

            # Simulate external deletion of the log file while logger stays alive.
            log.unlink()
            proc.stdin.write(b"2026-12-21T00:00:30.000Z pkg=46 hottest=49 fan=1200 load=1.1 ac=1 bat=100\n")
            proc.stdin.flush()
            proc.stdin.close()
            assert proc.wait(timeout=5) == 0, proc.stderr.read().decode("utf-8", errors="replace")

            lines = log.read_text(encoding="utf-8").splitlines()
            assert len(lines) == 1 and "pkg=46" in lines[0], lines
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def test_self_trim_and_continued_append():
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "thermal-history.log"
        proc = subprocess.Popen(
            [
                sys.executable, "-B", str(LOGGER), str(log),
                "--max-bytes", "1024",
                "--keep-bytes", "512",
                "--check-every", "5",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            assert proc.stdin is not None
            # Write 25 lines of ~60 bytes each (~1500 bytes), triggering trims.
            for i in range(25):
                line = f"2026-12-21T00:00:{i:02d}.000Z pkg={40+i} hottest={45+i} fan=1500 load=0.50\n"
                proc.stdin.write(line.encode("utf-8"))
                proc.stdin.flush()
            # Write 2 more lines after the trim on line 25 to ensure append hits the new inode.
            for i in (25, 26):
                line = f"2026-12-21T00:00:{i:02d}.000Z pkg={40+i} hottest={45+i} fan=1500 load=0.50\n"
                proc.stdin.write(line.encode("utf-8"))
                proc.stdin.flush()
            proc.stdin.close()
            assert proc.wait(timeout=5) == 0, proc.stderr.read().decode("utf-8", errors="replace")

            content = log.read_text(encoding="utf-8")
            lines = content.splitlines()
            assert len(content.encode("utf-8")) < 1024, f"expected trimmed size < 1024, got {len(content)}"
            # Every retained line must be a complete timestamped record (no truncated first line).
            for line in lines:
                assert line.startswith("2026-12-21T00:00:"), f"truncated line after trim: {line!r}"
            assert "pkg=66" in lines[-1], f"post-trim append lost: {lines[-3:]}"
            # No leftover temp files in directory.
            assert list(Path(tmp).iterdir()) == [log]
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


class RunningLogger:
    """A logger that has written one line and waits for the next."""

    def __init__(self, folder):
        self.log = Path(folder) / "thermal-history.log"
        self.process = subprocess.Popen([sys.executable, "-B", str(LOGGER), str(self.log)], stdin=subprocess.PIPE)

    def __enter__(self):
        self.send(b"first\n")
        deadline = time.monotonic() + 30
        while self.lines() != ["first"]:
            assert time.monotonic() < deadline, "the logger never wrote its first line"
            time.sleep(0.02)
        return self

    def __exit__(self, *_):
        self.process.kill()
        self.process.stdin.close()
        self.process.wait()

    def send(self, data):
        self.process.stdin.write(data)
        self.process.stdin.flush()

    def lines(self):
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def ended(self, what):
        try:
            assert self.process.wait(timeout=30) == 0, what
        except subprocess.TimeoutExpired:
            raise AssertionError(f"{what}: the logger went on waiting") from None


def test_stops_while_it_waits_for_a_line():
    for signum in (signal.SIGTERM, signal.SIGINT):
        with tempfile.TemporaryDirectory() as tmp, RunningLogger(tmp) as logger:
            logger.process.send_signal(signum)
            logger.ended(signum.name)
            assert logger.lines() == ["first"], logger.lines()


def test_stop_keeps_every_line_that_arrived():
    with tempfile.TemporaryDirectory() as tmp, RunningLogger(tmp) as logger:
        # Held still, it finds the lines and the signal together.
        logger.process.send_signal(signal.SIGSTOP)
        logger.send(b"second\nthird\nfourth\nunfinish")
        logger.process.send_signal(signal.SIGTERM)
        logger.process.send_signal(signal.SIGCONT)
        logger.ended("SIGTERM with lines waiting")
        assert logger.lines() == ["first", "second", "third", "fourth"], logger.lines()


def test_end_of_input_completes_the_last_line():
    with tempfile.TemporaryDirectory() as tmp, RunningLogger(tmp) as logger:
        logger.send(b"second\nlast")
        logger.process.stdin.close()
        logger.ended("end of input")
        assert logger.log.read_bytes() == b"first\nsecond\nlast\n", logger.lines()


def test_strace_only_per_file_fdatasync():
    strace = shutil.which("strace")
    if not strace:
        print("SKIP: strace not installed in this environment")
        return

    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "thermal-history.log"
        trace_file = Path(tmp) / "syscalls.trace"
        payload = (
            b"2026-12-21T00:00:00.000Z pkg=50 hottest=55 fan=1600 load=2.0 ac=1 bat=99\n"
            b"2026-12-21T00:00:30.000Z pkg=51 hottest=56 fan=1600 load=2.1 ac=1 bat=99\n"
        )
        res = subprocess.run(
            [
                strace, "-f", "-e", "trace=sync,syncfs,fsync,fdatasync",
                "-o", str(trace_file),
                sys.executable, "-B", str(LOGGER), str(log),
            ],
            input=payload,
            capture_output=True,
            timeout=15,
            check=True,
        )
        assert res.returncode == 0
        trace = trace_file.read_text(encoding="utf-8", errors="replace")
        assert not re.search(r"\bsync\(", trace), f"unexpected sync() syscall:\n{trace}"
        assert not re.search(r"\bsyncfs\(", trace), f"unexpected syncfs() syscall:\n{trace}"
        fdatasync_calls = re.findall(r"\bfdatasync\(", trace)
        assert len(fdatasync_calls) >= 2, f"expected >=2 fdatasync() calls, trace:\n{trace}"


def test_per_file_fdatasync_only_no_sync_or_fork():
    spec = importlib.util.spec_from_file_location("thermal_history_logger", LOGGER)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp) / "thermal-history.log"
        fdatasync_inodes: list[tuple[int, int]] = []
        real_fdatasync = os.fdatasync

        def spy_fdatasync(fd: int) -> None:
            st = os.fstat(fd)
            fdatasync_inodes.append((st.st_dev, st.st_ino))
            real_fdatasync(fd)

        def forbid(*_args, **_kwargs):
            raise AssertionError("forbidden whole-filesystem sync or subprocess call")

        received, sent = os.pipe()
        os.write(
            sent,
            b"2026-12-21T00:00:00.000Z pkg=50 hottest=55 fan=1600 load=2.0 ac=1 bat=99\n"
            b"2026-12-21T00:00:30.000Z pkg=51 hottest=56 fan=1600 load=2.1 ac=1 bat=99\n",
        )
        os.close(sent)
        with (
            open(received) as fake_stdin,
            mock.patch.object(os, "fdatasync", side_effect=spy_fdatasync),
            mock.patch.object(os, "sync", side_effect=forbid),
            mock.patch.object(os, "fsync", side_effect=forbid),
            mock.patch.object(sys, "stdin", fake_stdin),
        ):
            assert mod.run_logger(log) == 0

        log_st = os.stat(log)
        assert fdatasync_inodes == [
            (log_st.st_dev, log_st.st_ino),
            (log_st.st_dev, log_st.st_ino),
        ], f"expected fdatasync on log inode twice, got {fdatasync_inodes}"


def main() -> int:
    test_qml_has_no_syncfs_or_shell_sync()
    test_per_file_fdatasync_only_no_sync_or_fork()
    test_append_and_reopen_after_unlink()
    test_self_trim_and_continued_append()
    test_stops_while_it_waits_for_a_line()
    test_stop_keeps_every_line_that_arrived()
    test_end_of_input_completes_the_last_line()
    test_strace_only_per_file_fdatasync()
    print("PASS: thermal-history-logger tests")
    return 0


if __name__ == "__main__":
    sys.exit(main())
