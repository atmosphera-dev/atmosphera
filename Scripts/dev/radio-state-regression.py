#!/usr/bin/env python3
"""Radio state and power, with the real services and a controlled bus, child processes and timers.

Needs TMPDIR inside the assigned VM. Name cases to run only those.
"""
import importlib.util
from pathlib import Path
import re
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


CASES = {'radio-power': radios}


if __name__ == '__main__':
    for case in sys.argv[1:] or CASES:
        lease.run(case, 'Networking/BluetoothService.qml', CASES[case])
