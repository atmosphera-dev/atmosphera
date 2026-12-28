#!/usr/bin/env python3
"""Where the real mangowc backend shows each window, with scripted events,
and the commands it sends.

Run inside the project VM. The private QML module replaces only mangowc's
transport; the backend under test is copied unchanged from --source.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from fixture_profile import without_shell_overrides
from workspace_guard import require_disk_backed_paths

CASES = 6
MODULE = {
    'MangoConnection': 'property bool isConnected: true; signal connectionStateChanged()',
    'MangoEvents': '''
  signal clientsChanged(var clients)
  signal monitorsChanged(var monitors)
  signal tagsChanged(var tags)
  signal focusingClientChanged(var client)
  // Not named after the signals, whose names a property would take.
  property var latestClients: []
  property var latestMonitors: []
  onClientsChanged: clients => root.latestClients = clients
  onMonitorsChanged: monitors => root.latestMonitors = monitors
  function subscribeWatchStreams() {}
  function lastClientsSnapshot() { return latestClients; }
  function lastMonitorsSnapshot() { return latestMonitors; }
  function lastTagsSnapshot() { return []; }
  function lastFocusingClientSnapshot() { return {}; }
  function reset() { latestClients = []; latestMonitors = []; }''',
    'MangoActions': '''
  property var calls: []
  function focusWindow(id) { calls.push(["focusWindow", id]); }
  function closeWindow(id) { calls.push(["closeWindow", id]); }
  function dispatch(command, args) { calls.push([command].concat(args)); }
  function spawn(command) {}''',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    source = args.source.resolve()
    output = args.output.resolve()
    require_disk_backed_paths(output.parent, os.environ.get('TMPDIR', ''))
    output.mkdir()
    tree = output / 'tree'

    def write(name, content):
        path = tree / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    backend = (source / 'Services/Compositor/MangoServiceBackend.qml').read_text()
    write('Services/Compositor/MangoServiceBackend.qml', backend)
    write('Services/Compositor/qmldir', 'MangoServiceBackend 1.0 MangoServiceBackend.qml\n')
    for name in re.findall(r'import "../../Helpers/([^"/]+\.js)"', backend):
        (tree / 'Helpers').mkdir(exist_ok=True)
        shutil.copy2(source / 'Helpers' / name, tree / 'Helpers' / name)
    write('Commons/Logger.qml', 'pragma Singleton\nimport QtQml\nQtObject { function d() {} function i() {} function w() {} function e() {} }\n')
    write('Commons/qmldir', 'singleton Logger 1.0 Logger.qml\n')
    for name, body in MODULE.items():
        write(f'Mango/{name}.qml', f'pragma Singleton\nimport QtQml\nQtObject {{\n  id: root\n  {body.strip()}\n}}\n')
    write('Mango/qmldir', 'module Mango\n' + ''.join(f'singleton {name} 1.0 {name}.qml\n' for name in MODULE))
    write('shell.qml', (Path(__file__).parent / 'fixtures/mango-windows.qml.in').read_text())
    env = dict(without_shell_overrides(), QT_QPA_PLATFORM='offscreen', QML_IMPORT_PATH=str(tree), QML2_IMPORT_PATH=str(tree))
    log_path = output / 'shell.log'
    with log_path.open('x') as log:
        result = subprocess.run(['timeout', '--kill-after=3', '20', 'qs', '-p', str(tree), '--no-color'],
                                env=env, cwd=tree, stdout=log, stderr=subprocess.STDOUT, timeout=25)
    lines = [line.split('MANGO_RESULT|', 1)[1] for line in log_path.read_text().splitlines() if 'MANGO_RESULT|' in line]
    cases = json.loads(lines[-1]) if lines else []
    for case in cases:
        print(case['name'], 'PASS' if case['passed'] else 'FAIL', case.get('error', ''))
    passed = result.returncode == 0 and len(cases) == CASES and all(case['passed'] for case in cases)
    (output / 'result.json').write_text(json.dumps(dict(passed=passed, exit_code=result.returncode, cases=cases), indent=2) + '\n')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
