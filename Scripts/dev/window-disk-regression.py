#!/usr/bin/env python3
"""Check the session pipeline-cache link, rendering, sharing and startup order.

Run only in the assigned guest:
  python3 -B Scripts/dev/window-disk-regression.py --workspace NEW_DISK_BACKED_DIR
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from fixture_profile import isolated_profile, without_compositors
from presentation_harness import (
    add_execution_arguments, check_execution_paths, remaining_budget,
    run_harness, write_receipt,
)

CASES = ('link', 'no-link', 'shared', 'real-order')
FIXTURE = r'''
import QtQuick
import Quickshell
import Quickshell.Io
ShellRoot {
  id: root
  property int frames: 0
  property int stage: 0
  property bool complete: false
  property bool childDone: false
  property int rounds: Number(Quickshell.env("WINDOW_DISK_ROUNDS"))
  IpcHandler {
    target: "windowDisk"
    function quit(): void { Qt.quit(); }
  }
  GATE
  Component {
    id: windowComponent
    PanelWindow {
      id: panel
      visible: true
      implicitWidth: 200
      implicitHeight: 100
      color: "#3264a0"
      Component.onCompleted: console.log("WINDOW_DISK_WINDOW_CREATED")
      Rectangle { anchors.centerIn: parent; width: 40; height: 40; color: "orange" }
      Connections {
        target: panel.contentItem.Window.window
        function onFrameSwapped() {
          root.frames++;
          console.log("WINDOW_DISK_FRAME " + root.stage);
        }
      }
      Timer {
        interval: 20; running: true; repeat: true
        onTriggered: {
          if (root.complete) return;
          if (root.stage % 2 === 0 && root.frames > 0) {
            if (root.stage === root.rounds * 2 && root.childDone) {
              root.complete = true;
              console.log("WINDOW_DISK_DONE " + root.rounds);
            } else if (root.stage < root.rounds * 2) {
              panel.visible = false;
              root.stage++;
            }
          } else if (root.stage % 2 === 1 && !panel.backingWindowVisible) {
            root.frames = 0;
            panel.visible = true;
            root.stage++;
          }
        }
      }
    }
  }
  Process {
    running: true
    command: ["python3", "-c", "import os; print('WINDOW_DISK_CHILD', [name for name in ('QT_DISABLE_SHADER_DISK_CACHE', 'QSG_RHI_DISABLE_DISK_CACHE') if name in os.environ])"]
    stdout: SplitParser { onRead: line => console.log(line) }
    onExited: (code, status) => { root.childDone = code === 0; }
  }
}
'''
GATE = '''
  Loader { active: true; sourceComponent: windowComponent }
'''
REAL_GATE = '''
  Product.SettingsBootstrap { id: bootstrap }
  Product.SessionCacheLink {
    id: cacheLink
    onReadyChanged: if (ready) console.log("WINDOW_DISK_LINK_READY")
  }
  Loader {
    active: bootstrap.ready && cacheLink.ready
    sourceComponent: windowComponent
  }
'''


def pipeline_name():
    """Qt's supported LP64 build ABI names, matching QSysInfo::buildAbi."""
    cpu = {'aarch64': 'arm64'}.get(os.uname().machine, os.uname().machine)
    assert cpu in ('x86_64', 'arm64'), cpu
    return f'qtpipelinecache-{cpu}-little_endian-lp64'


def run_link(source, env):
    """Run the actual product script, not a duplicate of its implementation."""
    return subprocess.run(['bash', str(source / 'Scripts/bash/session-cache-link.sh')],
                          env=env, capture_output=True, text=True, timeout=10)


def unit_case(source, work, runtime, kind):
    """Exercise each filesystem branch using actual files and exit status."""
    case = work / ('unit-' + kind)
    case.mkdir()
    env = isolated_profile(case, home=True)
    run = runtime / ('u-' + kind)
    run.mkdir(mode=0o700)
    env['XDG_RUNTIME_DIR'] = str(run)
    link = Path(env['XDG_CACHE_HOME']) / 'quickshell' / pipeline_name()
    target = run / ('atmosphera-' + pipeline_name())
    link.parent.mkdir()
    if kind in ('ours', 'dangling', 'foreign'):
        if kind == 'ours':
            target.mkdir(mode=0o700)
            dest = target
        else:
            dest = case / 'other'
            if kind == 'foreign':
                dest.mkdir()
        link.symlink_to(dest)
    elif kind in ('old-cache', 'other-file'):
        link.mkdir()
        (link / 'qqpc_test').write_text('discardable')
        if kind == 'other-file':
            (link / 'keep').write_text('untouched')
    elif kind == 'no-runtime':
        env.pop('XDG_RUNTIME_DIR')
    elif kind == 'missing-runtime':
        env['XDG_RUNTIME_DIR'] = str(case / 'missing')
    elif kind == 'disk-runtime':
        disk = case / 'runtime'
        disk.mkdir()
        env['XDG_RUNTIME_DIR'] = str(disk)
    elif kind == 'target-link':
        other = case / 'target'
        other.mkdir()
        target.symlink_to(other)
    elif kind == 'relative-cache':
        env['XDG_CACHE_HOME'] = 'relative-cache'
        link = Path(env['HOME']) / '.cache/quickshell' / pipeline_name()
    if kind == 'concurrent':
        commands = [subprocess.Popen(['bash', str(source / 'Scripts/bash/session-cache-link.sh')],
                                    env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        outputs = [p.communicate(timeout=10) for p in commands]
        codes = [p.returncode for p in commands]
        assert codes == [0, 0], (codes, outputs)
    else:
        result = run_link(source, env)
        codes = [result.returncode]
        assert (result.returncode != 0) == (kind in ('other-file', 'target-link')), result.stderr
    if kind in ('no-runtime', 'missing-runtime', 'disk-runtime'):
        assert not link.exists() and not link.is_symlink()
        assert not target.exists()
    elif kind == 'foreign':
        assert link.is_symlink() and link.resolve() == case / 'other'
    elif kind == 'other-file':
        assert not link.is_symlink() and (link / 'keep').read_text() == 'untouched'
        assert not (link / 'qqpc_test').exists()
    elif kind == 'target-link':
        assert target.is_symlink() and not link.exists()
    else:
        assert link.is_symlink() and link.resolve() == target
        assert target.stat().st_uid == os.getuid() and target.stat().st_mode & 0o777 == 0o700
        assert not list(target.iterdir())
    return dict(case=kind, passed=True, exit_codes=codes)


def selftest(source, work, runtime):
    """Leave independent receipts even when the deliberate red mutation fails."""
    rows = []
    for kind in ('fresh', 'ours', 'dangling', 'foreign', 'old-cache', 'other-file',
                 'no-runtime', 'missing-runtime', 'disk-runtime', 'target-link',
                 'relative-cache', 'concurrent'):
        try:
            rows.append(unit_case(source, work, runtime, kind))
        except Exception as error:
            rows.append(dict(case=kind, passed=False, error=repr(error)))
    # The oracle itself must reject missing frames, leaked overrides and disk files.
    cache = work / 'oracle-cache'
    cache.mkdir()
    target = runtime / 'oracle-target'
    target.mkdir()
    (target / 'qqpc_test').write_text('pipeline')
    good = 'WINDOW_DISK_FRAME 0\nWINDOW_DISK_FRAME 2\nWINDOW_DISK_CHILD []\nWINDOW_DISK_DONE 1\n'
    assert outcome(good, cache, target, 'link', 1)['passed']
    assert not outcome(good.replace('FRAME 2', 'FRAME 1'), cache, target, 'link', 1)['passed']
    assert not outcome(good.replace('CHILD []', "CHILD ['QT_DISABLE_SHADER_DISK_CACHE']"), cache, target, 'link', 1)['passed']
    (cache / 'qtshadercache-test').mkdir()
    (cache / 'qtshadercache-test/file').touch()
    assert not outcome(good, cache, target, 'link', 1)['passed']
    (cache / 'qtshadercache-test/file').unlink()
    (cache / 'qqpc_test').touch()
    assert outcome(good, cache, target, 'no-link', 1)['passed']
    assert not outcome(good, cache, target, 'link', 1)['passed']
    (cache / 'qqpc_test').unlink()
    assert not outcome(good, cache, target, 'real-order', 1)['passed']
    ordered = 'WINDOW_DISK_LINK_READY\nWINDOW_DISK_WINDOW_CREATED\n' + good
    assert outcome(ordered, cache, target, 'real-order', 1)['passed']
    (work / 'units.json').write_text(json.dumps(rows, indent=2) + '\n')
    return rows


def cache_files(cache):
    """Physical traversal does not follow the link into session memory."""
    names = [path.relative_to(cache) for path in cache.rglob('*') if path.is_file() and not path.is_symlink()]
    return dict(pipeline=sorted(str(name) for name in names if name.name.startswith('qqpc_')),
                shader=sorted(str(name) for name in names if any(part.startswith('qtshadercache-') for part in name.parts)))


def outcome(log, cache, target, case, rounds):
    """Observe rendered lifecycle, inherited environment and actual cache files."""
    files = cache_files(cache)
    memory = sorted(p.name for p in target.glob('qqpc_*') if p.is_file())
    first = 'WINDOW_DISK_FRAME 0' in log
    second = f'WINDOW_DISK_FRAME {rounds * 2}' in log
    child = 'WINDOW_DISK_CHILD []' in log
    complete = f'WINDOW_DISK_DONE {rounds}' in log
    caches = bool(files['pipeline']) and not files['shader'] if case == 'no-link' else bool(memory) and not any(files.values())
    order = case != 'real-order' or (0 <= log.find('WINDOW_DISK_LINK_READY') < log.find('WINDOW_DISK_WINDOW_CREATED'))
    warnings = [line for line in log.splitlines() if re.search(r'warn|error', line, re.I) and 'pipeline' in line.lower()]
    return dict(passed=first and second and child and complete and caches and order and not warnings,
                cache_files=files, memory_files=memory, first_frame=first, reshown_frame=second,
                child_unaffected=child, completed=complete, startup_order=order, pipeline_warnings=warnings)


def wait_for(predicate, processes):
    """Bound waiting by the existing harness deadline, never by a speed assertion."""
    end = time.monotonic() + min(45, remaining_budget())
    while not predicate():
        assert all(p.poll() is None for p in processes), 'fixture exited before completion'
        assert time.monotonic() < end, 'fixture wait expired'
        time.sleep(.03)


def fixture_entry(source, case, name, real_order=False):
    """Use the product component in a ShellRoot with the production Loader gate."""
    entry = case / (name + '.qml')
    # Commons' module scan resolves its transitive imports before constructing
    # the bootstrap. Give it the same namespace layout as the installed tree.
    for folder in source.iterdir():
        if not folder.is_dir() or folder.name.startswith('.'):
            continue
        path = case / folder.name
        if not path.exists():
            path.symlink_to(folder, target_is_directory=True)
    pragmas = '\n'.join(line for line in (source / 'shell.qml').read_text().splitlines() if line.startswith('//@ pragma Env'))
    imports = 'import "Commons" as Product\n' if real_order else ''
    entry.write_text(pragmas + '\n' + imports + FIXTURE.replace('GATE', REAL_GATE if real_order else GATE))
    return entry


def render_case(source, work, runtime, kind):
    """One profile; shared starts two fixtures together, then observes a third seed."""
    case = work / kind
    case.mkdir()
    profile = case / 'profile'
    profile.mkdir()
    env = isolated_profile(profile, home=True)
    env.update(WAYLAND_DISPLAY='wayland-1', QSG_INFO='1', WINDOW_DISK_ROUNDS='20' if kind == 'shared' else '1')
    env['XDG_RUNTIME_DIR'] = str(runtime)
    target = runtime / ('atmosphera-' + pipeline_name())
    # Each case has its own tmpfs target, while compositor and socket paths stay short.
    if target.exists():
        for file in target.iterdir():
            file.unlink()
    if kind in ('link', 'shared'):
        run_link(source, env)
    processes, handles, entries, logs = [], [], [], []
    try:
        for name in (('a', 'b') if kind == 'shared' else ('a',)):
            entry = fixture_entry(source, case, name, kind == 'real-order')
            log = case / (name + '.log')
            handle = log.open('w')
            processes.append(subprocess.Popen(['qs', '-n', '-p', str(entry), '--no-color'], env=env, stdout=handle, stderr=subprocess.STDOUT))
            handles.append(handle)
            entries.append(entry)
            logs.append(log)
        wait_for(lambda: all(f'WINDOW_DISK_DONE {env["WINDOW_DISK_ROUNDS"]}' in log.read_text() for log in logs), processes)
        snapshots = [outcome(log.read_text(), profile / 'cache', target, kind, int(env['WINDOW_DISK_ROUNDS'])) for log in logs]
        seed = []
        if kind == 'shared':
            entry = fixture_entry(source, case, 'c')
            log = case / 'c.log'
            handle = log.open('w')
            third_env = dict(env, WINDOW_DISK_ROUNDS='0')
            processes.append(subprocess.Popen(['qs', '-n', '-p', str(entry), '--no-color'], env=third_env, stdout=handle, stderr=subprocess.STDOUT))
            handles.append(handle)
            entries.append(entry)
            logs.append(log)
            wait_for(lambda: 'WINDOW_DISK_DONE 0' in log.read_text(), processes)
            seed = [line for line in log.read_text().splitlines() if 'Attempting to seed pipeline cache' in line]
        for entry in entries:
            subprocess.run(['qs', '-p', str(entry), 'ipc', 'call', 'windowDisk', 'quit'], env=env,
                           check=True, capture_output=True, timeout=min(10, remaining_budget()))
        codes = [p.wait(timeout=min(10, remaining_budget())) for p in processes]
        warnings = [line for log in logs for line in log.read_text().splitlines()
                    if re.search(r'warn|error', line, re.I) and 'pipeline' in line.lower()]
        return dict(case=kind, passed=all(row['passed'] for row in snapshots) and not any(codes)
                    and not warnings and (kind != 'shared' or (len(snapshots[0]['memory_files']) == 1 and bool(seed))),
                    shells=snapshots, exit_codes=codes, third_start_seed=seed, pipeline_warnings=warnings)
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
        for handle in handles:
            handle.close()


def session(source, work):
    """Keep the existing compositor, lifetime harness and machine-readable receipt."""
    assert os.getpid() != 1
    config = work / 'sway.conf'
    config.write_text('output HEADLESS-1 mode 640x480\nxwayland disable\n')
    compositor = None
    rows = []
    runtime = Path(os.environ['XDG_RUNTIME_DIR'])
    try:
        with (work / 'compositor.log').open('w') as log:
            compositor = subprocess.Popen(['sway', '--unsupported-gpu', '-c', str(config)], stdout=log, stderr=subprocess.STDOUT)
        wait_for(lambda: (runtime / 'wayland-1').is_socket(), [compositor])
        for kind in CASES:
            try:
                row = render_case(source, work, runtime, kind)
            except Exception as error:
                row = dict(case=kind, passed=False, error=repr(error))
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
    args.source, args.workspace = args.source.resolve(), args.workspace.resolve()
    check_execution_paths(parser, args.workspace, source=args.source)
    virtual = subprocess.run(['systemd-detect-virt', '--vm'], capture_output=True, text=True, timeout=5)
    if virtual.returncode != 0:
        parser.error('run only inside the assigned virtual machine')
    if args.session:
        return session(args.source, args.workspace)
    args.workspace.mkdir()
    runtime_parent = Path('/run/user') / str(os.getuid())
    assert subprocess.check_output(['stat', '-f', '-c', '%T', str(runtime_parent)], text=True).strip() == 'tmpfs'
    runtime = Path(tempfile.mkdtemp(prefix='wd-', dir=runtime_parent))
    try:
        units = selftest(args.source, args.workspace, runtime)
        profile = args.workspace / 'profile'
        profile.mkdir()
        env = without_compositors(isolated_profile(profile, home=True))
        for name in ('QSG_RHI_DISABLE_DISK_CACHE', 'QT_DISABLE_SHADER_DISK_CACHE', 'QT_QUICK_BACKEND'):
            env.pop(name, None)
        env.update(XDG_RUNTIME_DIR=str(runtime), QT_QPA_PLATFORM='wayland', QSG_RHI_BACKEND='opengl',
                   LIBGL_ALWAYS_SOFTWARE='1', WLR_BACKENDS='headless', WLR_RENDERER='pixman', WLR_HEADLESS_OUTPUTS='1')
        execution = run_harness(['dbus-run-session', '--', sys.executable, '-B', str(Path(__file__).resolve()),
                                 '--session', '--source', str(args.source), '--workspace', str(args.workspace)],
                                args.workspace, env, args.budget)
        cases = args.workspace / 'cases.json'
        rows = json.loads(cases.read_text()) if cases.exists() else []
        receipt = dict(passed=len(rows) == len(CASES) and all(row['passed'] for row in rows + units), cases=rows, units=units)
        write_receipt(args.workspace, receipt, execution)
        print(json.dumps(receipt, indent=2))
        return 0 if receipt['passed'] else 1
    finally:
        shutil.rmtree(runtime)


if __name__ == '__main__':
    raise SystemExit(main())
