#!/usr/bin/env python3
"""Fault the wallpaper upgrade runner's stop IPC and graceful-exit wait."""

import importlib
import json
import os
from pathlib import Path
import subprocess
import sys

from fixture_profile import without_shell_overrides
from presentation_harness import require_disk_backed_paths, run_harness


upgrade = importlib.import_module('wallpaper-source-upgrade-regression')
STALL = '''
import os, subprocess, sys, time
from pathlib import Path
child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3600)'], start_new_session=True)
Path(sys.argv[1]).write_text(f'{child.pid} {os.readlink("/proc/self/ns/pid")}')
time.sleep(3600)
'''


def exercise(root, mode):
    work = root / mode
    marker = root / f'{mode}-child'
    original = AssertionError('original test assertion')

    def check():
        upgrade.wait_for('detached child launched', marker.exists)
        raise original

    def stop():
        if mode == 'ipc':
            raise subprocess.TimeoutExpired('sourceProof stop', 5)

    try:
        upgrade.boot_shell(work, [sys.executable, '-B', '-c', STALL, str(marker)], without_shell_overrides(),
                           check, stop, stop_timeout=0.2)
    except Exception as error:
        pid, ns = marker.read_text().split()
        parent_ns = os.readlink('/proc/self/ns/pid')
        leaked = ns == parent_ns and (Path('/proc') / pid).exists()
        receipt = work / 'execution.json'
        execution = json.loads(receipt.read_text()) if receipt.exists() else {}
        print(mode, repr(error), f'{leaked=}', execution, flush=True)
        cleanup_note = 'sourceProof stop' if mode == 'ipc' else 'did not exit after graceful stop'
        return (error is original and any(cleanup_note in note for note in getattr(error, '__notes__', ()))
                and not leaked and execution.get('namespace') == ns and ns != parent_ns
                and execution['cleanup_complete'] and not execution['remaining_pids'] and not execution['timed_out'])
    raise AssertionError('fault was not reported')


def main(root):
    require_disk_backed_paths(root, os.environ['TMPDIR'])
    root.mkdir()
    execution = run_harness([sys.executable, '-B', Path(__file__).resolve(), '--worker', root],
                            root, without_shell_overrides(), 12)
    print((root / 'shell.log').read_text(), end='')
    assert execution['exit_code'] == 0 and execution['cleanup_complete'] and not execution['timed_out'], execution


def check_descriptor_sampler():
    command = [sys.executable, '-B', '-c', upgrade.DESCRIPTOR_PROBE]
    sample = subprocess.run([*command, str(os.getpid())], capture_output=True, text=True, check=True, timeout=5)
    report = json.loads(sample.stdout)
    assert report['pid'] == os.getpid() and report['namespace'] == os.readlink('/proc/self/ns/pid'), report
    assert report['count'] > 0, report
    unrelated = subprocess.run([*command, '1'], capture_output=True, text=True, timeout=5)
    assert unrelated.returncode != 0 and 'is not the requesting shell' in unrelated.stderr, unrelated
    print('PASS: descriptor sampler only accepts its actual parent in the private namespace', flush=True)


def worker(root):
    check_descriptor_sampler()
    cases = root / 'cases'
    cases.mkdir()
    results = [exercise(cases, mode) for mode in ('ipc', 'wait')]
    assert all(results), results


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--worker':
        worker(Path(sys.argv[2]))
    else:
        main(Path(sys.argv[1]).resolve())
