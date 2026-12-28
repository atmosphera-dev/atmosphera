#!/usr/bin/env python3
"""Run consumer policy tests with recording lease endpoints in the assigned VM."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / 'Scripts/dev/fixtures/lease-consumers'


def write(root, name, contents):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents)


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f'Fixture requires one occurrence of {before!r}')
    return text.replace(before, after)


def mock_singletons(work, types):
    with (work / 'Mocks/qmldir').open('a') as qmldir:
        for name, body in types.items():
            qmldir.write(f'singleton {name} {name}.qml\n')
            write(work, f'Mocks/{name}.qml', f'pragma Singleton\nimport QtQuick\nQtObject {{ {body} }}\n')


def mock_module(work):
    types = {
        'Trace': '''property var busCalls: []
                    property var processCalls: []
                    property QtObject retryTimer
                    property QtObject manualTimer
                    function expect(actual, expected) {
                        if (JSON.stringify(actual) !== JSON.stringify(expected))
                            throw new Error(`Expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
                    }''',
        'I18n': 'function tr(key) { return key; }',
        'Logger': '''function d(...args) {} function i(...args) {}
                     function w(...args) {} function e(...args) {}''',
        'ToastService': 'function showNotice(...args) {} function showWarning(...args) {}',
    }
    write(work, 'Mocks/qmldir', '')
    mock_singletons(work, types)
    write(work, 'Helpers/BusLease.qml', '''import QtQuick
import "../Mocks"
QtObject {
    property var bus
    property string service
    property string kind
    signal failed(string error)
    function setWanted(path, spec) { Trace.busCalls.push([kind, service, path, spec]); }
}
''')
    write(work, 'Helpers/ProcessLease.qml', '''import QtQuick
import "../Mocks"
QtObject {
    signal failed(string error)
    signal started(var command)
    function setCommand(command, replace = false) { Trace.processCalls.push([command, replace]); }
    function retry() { Trace.processCalls.push("retry"); }
}
''')


def run(case, service, prepare, check=None):
    # "<fixture>:<state>" cases share one fixture and differ in what they prepare.
    fixture, _, state = case.partition(':')
    with TemporaryDirectory(prefix=f'lease-{fixture}-{state}', dir=os.environ['TMPDIR']) as scratch:
        work = Path(scratch)
        mock_module(work)
        source = (ROOT / 'Services' / service).read_text()
        source = replace_once(source, 'import qs.Commons', 'import "../../Mocks"')
        source = replace_once(source, 'import qs.Services.UI', '')
        source = prepare(work, source)
        write(work, 'Services/' + service, source)
        name = Path(service).stem
        qmldir = work / 'Services' / Path(service).parent / 'qmldir'
        with qmldir.open('a') as module:
            module.write(f'singleton {name} {name}.qml\n')
        write(work, 'shell.qml', (FIXTURES / f'{fixture}.qml.in').read_text())
        try:
            result = subprocess.run(['qs', '--no-color', '-p', str(work / 'shell.qml')],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    timeout=20, env=dict(os.environ, QT_QPA_PLATFORM='offscreen'))
        except subprocess.TimeoutExpired as error:
            print((error.stdout or b'').decode(errors='replace'), end='')
            raise
        print(result.stdout, end='')
        if result.returncode or f'PASS lease-{fixture}' not in result.stdout:
            raise SystemExit(1)
        if check:
            check(work)
            print(f'PASS lease-{case}')


def idle(work, source):
    for name in ('PluginSourceIdentity.js', 'sha256.js'):
        write(work, 'Helpers/' + name, (ROOT / 'Helpers' / name).read_text())
    # Holds each command until the case answers it.
    write(work, 'Helpers/OwnedProcess.js', '''.pragma library
var pending = [];
function run(parent, command, input, complete) { pending.push({command, complete}); }
''')
    return source


def bluetooth(work, source, events=False):
    mock_singletons(work, {
        'Time': 'signal resumed()',
        'Settings': f'property string cacheDir: "{work}/"\n' + '''
                        property QtObject data: QtObject {
                            property QtObject network: QtObject {
                                property bool bluetoothAutoConnect: false
                                property bool bluetoothRssiPollingEnabled: false
                            }
                        }''',
        'NetworkService': '''property bool wifiEnabled: true
                             property bool airplaneModeEnabled: false''',
        'Hardware': '''property QtObject adapter: null
                       property QtObject pairing: null''',
    })
    for helper in ('BluetoothPairing.js', 'BluetoothUtils.js'):
        write(work, 'Helpers/' + helper, (ROOT / 'Helpers' / helper).read_text())
    write(work, 'Services/Networking/qmldir', 'BluetoothRssi BluetoothRssi.qml\nPairingStub PairingStub.qml\n')
    if events:
        source = replace_once(source, 'import DBus 1.0\n', '')
        rssi = (ROOT / 'Services/Networking/BluetoothRssi.qml').read_text()
        write(work, 'Services/Networking/BluetoothRssi.qml',
              rssi.replace('import DBus 1.0\n', '').replace('import QtQuick\n', 'import QtQuick\nimport "../../Mocks"\n'))
        mock_bluez_bus(work)
        write(work, 'bluetooth_devices.json', json.dumps(SAVED_DEVICES))
    else:
        write(work, 'Services/Networking/BluetoothRssi.qml', '''import QtQuick
QtObject {
    property bool enabled
    property var connectedDevices
    function getPercent(device) { return null; }
    function setDevicePresent(path, present) {}
    function ownerChanged(available) {}
}
''')
    write(work, 'Services/Networking/PairingStub.qml', '''import QtQuick
import "../../Mocks"
QtObject {
    property bool running: false
    property bool stdinEnabled: false
    property var command
    property var stdout
    property var environment
    property var written: []
    signal exited(int exitCode, int exitStatus)
    function write(line) { if (running && stdinEnabled) written.push(line); }
    // Like Quickshell, running stays set until the child exits.
    property bool alive: false
    onRunningChanged: {
        if (running) alive = true;
        else if (alive) running = true;
    }
    function finish(exitCode) { alive = false; running = false; exited(exitCode, 0); }
    Component.onCompleted: Hardware.pairing = this
}
''')
    source = replace_once(source, 'property BluetoothAdapter adapter: Bluetooth.defaultAdapter',
                          'property QtObject adapter: Hardware.adapter')
    return replace_once(source, 'Process {\n    id: pairingProcess', 'PairingStub {\n    id: pairingProcess')


# The refusal has no adapter, as earlier versions saved it.
SAVED_DEVICES = {'autoConnectSettings': {f'01:00:00:00:00:{index:02d}': {'autoConnect': True} for index in range(2, 7)},
                 'consentWithheld': {'01:00:00:00:00:06': True}}
BROKEN_FILE = '{"consentWithheld": {"01:00:00:00:00:06"'


def bluetooth_cache(state):
    """The fixture changes both records before the shell has read the saved file."""
    def prepare(work, source):
        source = bluetooth(work, source, events=True)
        path = work / 'bluetooth_devices.json'
        if state == 'missing':
            path.unlink()
        elif state == 'broken':
            path.write_text(BROKEN_FILE)
        elif state == 'unreadable':
            path.chmod(0o200)
        return source

    def check(work):
        path = work / 'bluetooth_devices.json'
        path.chmod(0o600)
        if state == 'broken':
            assert path.read_text() == BROKEN_FILE, path.read_text()
            return
        found = json.loads(path.read_text())
        if state == 'unreadable':
            assert found == SAVED_DEVICES, found
            return
        saved = SAVED_DEVICES if state == 'saved' else {'autoConnectSettings': {}, 'consentWithheld': {}}
        changed = {'autoConnect': True, 'deviceName': 'Changed'}
        assert found['autoConnectSettings'] == saved['autoConnectSettings'] | {'01:00:00:00:00:09': changed}, found
        assert found['consentWithheld'] == saved['consentWithheld'] | {'0A:00:00:00:00:00/01:00:00:00:00:09': True}, found

    return prepare, check


def mock_bluez_bus(work):
    mock_singletons(work, {
        'SystemBus': '''id: bus
                        property var watchers: []
                        property var calls: []
                        property var addresses: ({"/org/bluez/hci0": "0A:00:00:00:00:00", "/org/bluez/hci1": "0A:00:00:00:00:01"})
                        property Component replyFactory: Component {
                            QtObject {
                                id: pending
                                property var value
                                property bool isError: false
                                property var error: ({message: "controlled failure"})
                                signal finished()
                                function complete(result, failed = false) {
                                    pending.value = result;
                                    pending.isError = failed;
                                    finished();
                                }
                            }
                        }
                        function asyncCall(request) {
                            const reply = replyFactory.createObject(bus);
                            if (request.member === "Get" && request.arguments[1] === "Address")
                                Qt.callLater(() => reply.complete(addresses[request.path], !addresses[request.path]));
                            else
                                calls.push({request, reply});
                            return reply;
                        }
                        function take(path, member) {
                            const i = calls.findIndex(call => call.request.path === path && call.request.member === member);
                            if (i === -1) throw new Error(`Missing ${member} for ${path}`);
                            return calls.splice(i, 1)[0].reply;
                        }
                        function deliver(path, iface, member, args) {
                            for (const watcher of watchers.slice()) {
                                if (watcher.enabled && watcher.path === path && watcher.iface === iface &&
                                        (watcher.member === "" || watcher.member === member))
                                    watcher.received(member, args);
                            }
                        }''',
    })
    with (work / 'Mocks/qmldir').open('a') as qmldir:
        qmldir.write('DBusSignalWatcher DBusSignalWatcher.qml\nDBusServiceWatcher DBusServiceWatcher.qml\n')
    write(work, 'Mocks/DBusSignalWatcher.qml', '''import QtQuick
QtObject {
    id: watcher
    property var connection
    property string service
    property string path
    property string iface
    property string member
    property bool enabled: true
    signal received(string member, var args)
    Component.onCompleted: SystemBus.watchers.push(watcher)
    Component.onDestruction: SystemBus.watchers = SystemBus.watchers.filter(item => item !== watcher)
}
''')
    write(work, 'Mocks/DBusServiceWatcher.qml', '''import QtQuick
QtObject {
    property var connection
    property string service
    property bool registered: true
    signal ownerChanged(string oldOwner, string newOwner)
}
''')


def night_light(work, source):
    write(work, 'Helpers/NightLightPosition.js', (ROOT / 'Helpers/NightLightPosition.js').read_text())
    mock_singletons(work, {
        'Time': 'signal resumed()',
        'LocationService': '''property bool coordinatesReady: false
                              property real stableLatitude: 47
                              property real stableLongitude: -122''',
        'Settings': '''property QtObject data: QtObject {
                           property QtObject nightLight: QtObject {
                               property bool enabled: false
                               property bool forced: false
                               property bool autoSchedule: true
                               property int nightTemp: 3000
                               property int dayTemp: 6500
                               property string manualSunrise: "06:00"
                               property string manualSunset: "18:00"
                           }
                       }''',
    })
    # Deliver retry expiry by event, not by waiting for the production delay.
    write(work, 'Mocks/RetryTimer.qml', '''import QtQuick
QtObject {
    property bool manual: false
    property int interval
    property bool repeat
    property bool running: false
    signal triggered()
    function start() { running = true; }
    function restart() { running = true; }
    function stop() { running = false; }
    function expire() {
        if (!running) return;
        running = repeat;
        triggered();
    }
    Component.onCompleted: manual ? Trace.manualTimer = this : Trace.retryTimer = this
}
''')
    with (work / 'Mocks/qmldir').open('a') as qmldir:
        qmldir.write('RetryTimer RetryTimer.qml\n')
    source = replace_once(source, 'Timer {\n    id: restartTimer', 'RetryTimer {\n    id: restartTimer')
    source = replace_once(source, 'Timer {\n    id: manualScheduleTimer',
                          'RetryTimer {\n    manual: true\n    id: manualScheduleTimer')
    # The manual-schedule case moves sunset while staying in the night phase.
    return source.replace('var now = new Date();', 'var now = new Date(2026, 0, 1, 20, 0, 0);')


if __name__ == '__main__':
    cases = {'idle': ('Power/IdleInhibitorService.qml', idle),
             'bluetooth': ('Networking/BluetoothService.qml', bluetooth),
             'bluetooth-events': ('Networking/BluetoothService.qml', lambda work, source: bluetooth(work, source, events=True)),
             'bluetooth-adapters': ('Networking/BluetoothService.qml', lambda work, source: bluetooth(work, source, events=True)),
             **{f'bluetooth-cache:{state}': ('Networking/BluetoothService.qml', *bluetooth_cache(state))
                for state in ('saved', 'missing', 'unreadable', 'broken')},
             'night-light': ('Location/NightLightService.qml', night_light)}
    for case in sys.argv[1:] or cases:
        run(case, *cases[case])
