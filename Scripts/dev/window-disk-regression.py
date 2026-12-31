#!/usr/bin/env python3
"""Window entry pragmas keep both of Qt's shader caches off the disk, without leaking to children.

Run only in the assigned VM:
  python3 -B Scripts/dev/window-disk-regression.py --workspace NEW_DISK_BACKED_DIR
Each entry's real pragmas render, hide and re-show a layer-shell window, and
neither cache may leave a file. Two controls show that the check sees both:
without the pragma the pipeline cache (qqpc_*) must appear, and with only
QSG_RHI_DISABLE_DISK_CACHE the per-shader cache (qtshadercache-*), which Qt
uses as soon as the pipeline cache is off.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from fixture_profile import isolated_profile, without_compositors
from presentation_harness import (
    add_execution_arguments, check_execution_paths, remaining_budget,
    run_harness, write_receipt,
)

ENTRIES = ('shell.qml', 'Quickshell/atmosphera-lockscreen/shell.qml',
           'Quickshell/atmosphera-emergency-lock/shell.qml')
DISABLE = '//@ pragma Env QT_DISABLE_SHADER_DISK_CACHE=1'
PIPELINE_ONLY = '//@ pragma Env QSG_RHI_DISABLE_DISK_CACHE=1'
# What stands in for the entry's line, and the one cache that must then leave files.
CASES = {'entry': (DISABLE, None), 'no-line': (None, 'pipeline'), 'pipeline-only': (PIPELINE_ONLY, 'shader')}
FIXTURE = r'''
import QtQuick
import Quickshell
import Quickshell.Io
ShellRoot {
  id: root
  property int frames: 0
  property int stage: 0
  property bool childDone: false
  PanelWindow {
    id: panel
    visible: true
    implicitWidth: 200
    implicitHeight: 100
    color: "#3264a0"
    Rectangle { anchors.centerIn: parent; width: 40; height: 40; color: "orange" }
  }
  Connections {
    target: panel.contentItem.Window.window
    function onFrameSwapped() {
      root.frames++;
      console.log("WINDOW_DISK_FRAME " + root.stage);
    }
  }
  Process {
    running: true
    command: ["python3", "-c", "import os; print('WINDOW_DISK_CHILD', [name for name in ('QT_DISABLE_SHADER_DISK_CACHE', 'QSG_RHI_DISABLE_DISK_CACHE') if name in os.environ])"]
    stdout: SplitParser { onRead: line => console.log(line) }
    onExited: (code, status) => { root.childDone = code === 0; }
  }
  Timer {
    interval: 20; running: true; repeat: true
    onTriggered: {
      if (root.stage === 0 && root.frames > 0) {
        panel.visible = false;
        root.stage = 1;
      } else if (root.stage === 1 && !panel.backingWindowVisible) {
        root.frames = 0;
        panel.visible = true;
        root.stage = 2;
      } else if (root.stage === 2 && root.frames > 0 && root.childDone) {
        console.log("WINDOW_DISK_DONE");
        Qt.quit();
      }
    }
  }
}
'''


def pragma_lines(entry, case='entry'):
    """The entry's application environment; a control changes only the cache line."""
    lines = [line for line in entry.read_text().splitlines() if line.startswith('//@ pragma')]
    if case != 'entry':
        lines = [line for line in lines if line != DISABLE] + [line for line in [CASES[case][0]] if line]
    return '\n'.join(lines)


def cache_files(cache):
    """The files each of Qt's two shader caches left anywhere under the cache folder."""
    names = [path.relative_to(cache) for path in cache.rglob('*') if path.is_file()]
    return dict(pipeline=sorted(str(name) for name in names if name.name.startswith('qqpc_')),
                shader=sorted(str(name) for name in names if any(part.startswith('qtshadercache-') for part in name.parts)))


def outcome(log, cache, case, exit_code):
    """Check lifecycle evidence and the actual cache tree, not pragma spelling."""
    files = cache_files(cache)
    first = 'WINDOW_DISK_FRAME 0' in log
    second = 'WINDOW_DISK_FRAME 2' in log
    child = 'WINDOW_DISK_CHILD []' in log
    complete = 'WINDOW_DISK_DONE' in log
    return dict(passed=exit_code == 0 and first and second and child and complete
                and [name for name, found in files.items() if found] == [name for name in [CASES[case][1]] if name],
                cache_files=files, first_frame=first, reshown_frame=second,
                child_unaffected=child, completed=complete, exit_code=exit_code)


def selftest(work):
    """Quick unit controls for pragma selection and the result oracle."""
    entry = work / 'entry.txt'
    entry.write_text('//@ pragma Env OTHER=1\n' + DISABLE + '\nimport Quickshell\n')
    assert pragma_lines(entry) == '//@ pragma Env OTHER=1\n' + DISABLE
    assert pragma_lines(entry, 'no-line') == '//@ pragma Env OTHER=1'
    assert pragma_lines(entry, 'pipeline-only') == '//@ pragma Env OTHER=1\n' + PIPELINE_ONLY
    log = 'WINDOW_DISK_FRAME 0\nWINDOW_DISK_FRAME 2\nWINDOW_DISK_CHILD []\nWINDOW_DISK_DONE\n'
    found = dict(none=(), pipeline=('qtpipelinecache-x/qqpc_test',), shader=('qtshadercache-x/test',))
    found['both'] = found['pipeline'] + found['shader']
    for name, files in found.items():
        cache = work / ('unit-cache-' + name)
        cache.mkdir()
        for file in files:
            (cache / file).parent.mkdir()
            (cache / file).touch()
        for case, (_line, expected) in CASES.items():
            assert outcome(log, cache, case, 0)['passed'] == (name == (expected or 'none'))
    cache = work / 'unit-cache-none'
    assert not outcome(log.replace('FRAME 2', 'FRAME 1'), cache, 'entry', 0)['passed']
    assert not outcome(log.replace('CHILD []', "CHILD ['QT_DISABLE_SHADER_DISK_CACHE']"), cache, 'entry', 0)['passed']
    assert not outcome(log, cache, 'entry', 1)['passed']
    print('PASS oracle-and-pragma-unit-controls', flush=True)


def session(source, work):
    """Own one headless compositor and an independent cache profile per case."""
    assert os.getpid() != 1
    config = work / 'sway.conf'
    config.write_text('output HEADLESS-1 mode 640x480\nxwayland disable\n')
    compositor = None
    rows = []
    try:
        with (work / 'compositor.log').open('w') as log:
            compositor = subprocess.Popen(['sway', '--unsupported-gpu', '-c', str(config)],
                                          stdout=log, stderr=subprocess.STDOUT)
        end = time.monotonic() + min(15, remaining_budget())
        runtime = Path(os.environ['XDG_RUNTIME_DIR'])
        while not (runtime / 'wayland-1').is_socket():
            assert compositor.poll() is None and time.monotonic() < end, 'private compositor startup failed'
            time.sleep(.05)
        for index, name in enumerate(ENTRIES):
            for kind in CASES:
                case = work / f'{index}-{kind}'
                case.mkdir()
                profile = case / 'profile'
                profile.mkdir()
                child_env = isolated_profile(profile, home=True)
                child_env['WAYLAND_DISPLAY'] = 'wayland-1'
                entry = case / 'shell.qml'
                entry.write_text(pragma_lines(source / name, kind) + '\n' + FIXTURE)
                result = subprocess.run(['qs', '-p', str(entry), '--no-color'], env=child_env,
                                        capture_output=True, text=True, timeout=min(35, remaining_budget()))
                text = result.stdout + result.stderr
                (case / 'shell.log').write_text(text)
                row = dict(entry=name, case=kind,
                           **outcome(text, profile / 'cache', kind, result.returncode))
                rows.append(row)
                print(json.dumps(row), flush=True)
        (work / 'cases.json').write_text(json.dumps(rows, indent=2) + '\n')
        return 0 if all(row['passed'] for row in rows) else 1
    finally:
        if compositor is not None and compositor.poll() is None:
            compositor.terminate()
            compositor.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--session', action='store_true', help=argparse.SUPPRESS)
    add_execution_arguments(parser)
    args = parser.parse_args()
    # The harness starts its child in the workspace; relative paths would move.
    args.source, args.workspace = args.source.resolve(), args.workspace.resolve()
    check_execution_paths(parser, args.workspace, source=args.source)
    virtual = subprocess.run(['systemd-detect-virt', '--vm'], capture_output=True, text=True, timeout=5)
    if virtual.returncode != 0:
        parser.error('run only inside the assigned virtual machine')
    if args.session:
        return session(args.source, args.workspace)
    args.workspace.mkdir()
    selftest(args.workspace)
    profile = args.workspace / 'profile'
    profile.mkdir()
    env = without_compositors(isolated_profile(profile, home=True))
    # Do not let a caller's diagnostic override make the negative control green.
    for name in ('QSG_RHI_DISABLE_DISK_CACHE', 'QT_DISABLE_SHADER_DISK_CACHE', 'QT_QUICK_BACKEND'):
        env.pop(name, None)
    runtime = args.workspace / 'run'
    runtime.mkdir(mode=0o700)
    env.update(XDG_RUNTIME_DIR=str(runtime), QT_QPA_PLATFORM='wayland', QSG_RHI_BACKEND='opengl',
               LIBGL_ALWAYS_SOFTWARE='1', WLR_BACKENDS='headless', WLR_RENDERER='pixman',
               WLR_HEADLESS_OUTPUTS='1')
    execution = run_harness(['dbus-run-session', '--', sys.executable, '-B', str(Path(__file__).resolve()),
                             '--session', '--source', str(args.source), '--workspace', str(args.workspace)],
                            args.workspace, env, args.budget)
    cases = args.workspace / 'cases.json'
    rows = json.loads(cases.read_text()) if cases.exists() else []
    receipt = dict(passed=len(rows) == len(ENTRIES) * len(CASES) and all(row['passed'] for row in rows), cases=rows)
    write_receipt(args.workspace, receipt, execution)
    print(json.dumps(receipt, indent=2))
    return 0 if receipt['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
