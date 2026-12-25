#!/usr/bin/env python3
"""Radio state, radio power and wired details, with the real services and a controlled bus, child processes and timers.

Needs TMPDIR inside the assigned VM. Name cases to run only those.
"""
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from fixture_profile import without_shell_overrides


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('lease_consumer_units', ROOT / 'Scripts/dev/lease-consumer-units.py')
lease = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lease)

# Records each child instead of starting it. The case decides how it ends.
CHILDREN = '''.pragma library
var started = [];
function run(parent, command, input, complete) { started.push({command, complete}); }
function take() {
    if (!started.length) throw new Error("No child process was started");
    return started.shift();
}
function finish(child, error) {
    child.complete({success: !error, error: error || "", stderr: "", stdout: ""});
}
'''
# Expires when the case says so, never by waiting.
TIMER = '''import QtQuick
import "../../Mocks"
QtObject {
    id: timer
    property string name
    property int interval
    property bool repeat
    property bool running: false
    signal triggered()
    function start() { running = true; }
    function restart() { running = true; }
    function stop() { running = false; }
    Component.onCompleted: Clock.timers.push(timer)
}
'''


def controlled_timers(source):
    return re.sub(r'\bTimer \{\n    id: (\w+)\n', r'ControlledTimer {\n    id: \1\n    name: "\1"\n', source)


def copy(work, *names):
    """Files that an older source doesn't have are left out, so its cases fail by themselves."""
    for name in names:
        if (ROOT / name).exists():
            lease.write(work, name, (ROOT / name).read_text())


def radios(work, source):
    source = lease.bluetooth(work, source, events=True)
    lease.write(work, 'Helpers/OwnedProcess.js', CHILDREN)
    lease.write(work, 'Services/Networking/ControlledTimer.qml', TIMER)
    with (work / 'Services/Networking/qmldir').open('a') as qmldir:
        qmldir.write('ControlledTimer ControlledTimer.qml\n')
        if (ROOT / 'Services/Networking/RfkillService.qml').exists():
            qmldir.write('singleton RfkillService RfkillService.qml\n')
    copy(work, 'Helpers/RfkillQueue.js', 'Services/Networking/RfkillService.qml')
    lease.mock_singletons(work, {
        'Clock': '''property var timers: []
                    function expire() {
                        for (const timer of timers.filter(timer => timer.running)) {
                            timer.running = timer.repeat;
                            timer.triggered();
                        }
                    }'''})
    lease.write(work, 'Mocks/ToastService.qml', '''pragma Singleton
import QtQuick
QtObject {
    property var shown: []
    function showNotice(title, description, icon) { shown.push([title, description, icon]); }
    function showWarning(title, description) { shown.push([title, description, "warning"]); }
    function take() { return shown.splice(0); }
}
''')
    return controlled_timers(source)


def network(work, source):
    """Both real services. Only NetworkManager and rfkill are stand-ins."""
    source = radios(work, source)
    qmldir = work / 'Mocks/qmldir'
    qmldir.write_text(lease.replace_once(qmldir.read_text(), 'singleton NetworkService NetworkService.qml\n', ''))
    lease.mock_singletons(work, {
        'NmState': '''property bool available: true
                      property int epoch: 1
                      property var manager: ({})
                      property var devices: ({"/wifi": {path: "/wifi", ready: true, deviceType: 2, ifname: "wlan0"}})
                      property var profiles: ({})
                      property var accessPoints: ({})
                      property var activeConnections: ({})
                      property var scans: []
                      property var refreshed: []
                      function requestScan(path, done) { scans.push(path); return "scan"; }
                      function reconcileDevice(path) { refreshed.push(path); }''',
        'Detached': '''property var commands: []
                       function run(command) { commands.push(command); }'''})
    copy(work, 'Helpers/RadioState.js')
    service = (ROOT / 'Services/Networking/NetworkService.qml').read_text()
    service = lease.replace_once(service, 'import qs.Commons\n', 'import "../../Mocks"\n')
    service = lease.replace_once(service, 'import qs.Services.Networking\nimport qs.Services.UI\n', '')
    # No radio command may start this way. One that does is recorded, not run.
    service = service.replace('Quickshell.execDetached(', 'Detached.run(')
    lease.write(work, 'Services/Networking/NetworkService.qml', controlled_timers(service))
    with (work / 'Services/Networking/qmldir').open('a') as module:
        module.write('singleton NetworkService NetworkService.qml\n')
    return source


def units():
    runner = shutil.which('qmltestrunner') or '/usr/lib/qt6/bin/qmltestrunner'
    for name in ('tst_radio_state.qml', 'tst_rfkill_queue.qml'):
        subprocess.run([runner, '-input', str(ROOT / 'Scripts/dev/fixtures' / name)], check=True,
                       env=dict(without_shell_overrides(), QT_QPA_PLATFORM='offscreen'), timeout=60)


def enum_uses(root=ROOT):
    """Every Type.Name that the shell's QML takes from Quickshell.Bluetooth."""
    uses = set()
    for path in root.rglob('*.qml'):
        text = path.read_text()
        if 'Scripts' not in path.relative_to(root).parts and re.search(r'^import Quickshell\.Bluetooth\b', text, re.M):
            uses.update(re.findall(r'\b(?:Bluetooth|BluetoothAdapter|BluetoothDevice)(?:State)?\.[A-Z]\w*', text))
    return sorted(uses)


def unknown_enums(names):
    """The names that the real module doesn't define."""
    lines = '\n'.join(f'    if (typeof {name} !== "number") console.info("UNKNOWN {name}");' for name in names)
    with TemporaryDirectory(prefix='enums-', dir=os.environ['TMPDIR']) as scratch:
        shell = Path(scratch) / 'shell.qml'
        shell.write_text('import QtQuick\nimport Quickshell\nimport Quickshell.Bluetooth\nScope {\n  Component.onCompleted: {\n'
                         f'{lines}\n    console.info("ENUMS CHECKED");\n    Qt.callLater(Qt.quit);\n  }}\n}}\n')
        result = subprocess.run(['qs', '--no-color', '-p', str(shell)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, timeout=20, env=dict(without_shell_overrides(), QT_QPA_PLATFORM='offscreen'))
    assert 'ENUMS CHECKED' in result.stdout, result.stdout
    return re.findall(r'UNKNOWN (\S+)', result.stdout)


def enums():
    names = enum_uses()
    print('Enum names in use:', ', '.join(names))
    assert names, 'no enum name found, so the scan is broken'
    assert unknown_enums([*names, 'BluetoothAdapter.NoSuchState']) == ['BluetoothAdapter.NoSuchState'], \
        unknown_enums(names)


CASES = {'radio-power': radios, 'radio-airplane': network, 'ethernet-details': network}


if __name__ == '__main__':
    checks = {'units': units, 'enums': enums}
    for case in sys.argv[1:] or (*checks, *CASES):
        if case in checks:
            checks[case]()
        else:
            lease.run(case, 'Networking/BluetoothService.qml', CASES[case])
