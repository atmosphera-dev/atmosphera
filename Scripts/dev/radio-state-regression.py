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


def radios(work, source):
    source = lease.bluetooth(work, source, events=True)
    lease.write(work, 'Helpers/OwnedProcess.js', CHILDREN)
    lease.write(work, 'Services/Networking/ControlledTimer.qml', TIMER)
    with (work / 'Services/Networking/qmldir').open('a') as qmldir:
        qmldir.write('ControlledTimer ControlledTimer.qml\n')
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
                       function run(command) { commands.push(command); }
                       function take() { return commands.splice(0); }'''})
    # The parent of these changes has no such helper.
    helper = ROOT / 'Helpers/RadioState.js'
    if helper.exists():
        lease.write(work, 'Helpers/RadioState.js', helper.read_text())
    service = (ROOT / 'Services/Networking/NetworkService.qml').read_text()
    service = lease.replace_once(service, 'import qs.Commons\n', 'import "../../Mocks"\n')
    service = lease.replace_once(service, 'import qs.Services.Networking\nimport qs.Services.UI\n', '')
    service = lease.replace_once(service, 'Quickshell.execDetached(', 'Detached.run(')
    lease.write(work, 'Services/Networking/NetworkService.qml', controlled_timers(service))
    with (work / 'Services/Networking/qmldir').open('a') as module:
        module.write('singleton NetworkService NetworkService.qml\n')
    return source


def units():
    runner = shutil.which('qmltestrunner') or '/usr/lib/qt6/bin/qmltestrunner'
    subprocess.run([runner, '-input', str(ROOT / 'Scripts/dev/fixtures/tst_radio_state.qml')], check=True,
                   env=dict(os.environ, QT_QPA_PLATFORM='offscreen'), timeout=60)


CASES = {'radio-power': radios, 'radio-airplane': network, 'ethernet-details': network}


if __name__ == '__main__':
    for case in sys.argv[1:] or ('units', *CASES):
        if case == 'units':
            units()
        else:
            lease.run(case, 'Networking/BluetoothService.qml', CASES[case])
