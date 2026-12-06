#!/usr/bin/env python3
"""Run consumer policy tests with recording lease endpoints in the assigned VM."""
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


def run(case, service, prepare):
    with TemporaryDirectory(prefix=f'lease-{case}-', dir=os.environ['TMPDIR']) as scratch:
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
        write(work, 'shell.qml', (FIXTURES / f'{case}.qml.in').read_text())
        result = subprocess.run(['qs', '--no-color', '-p', str(work / 'shell.qml')],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                timeout=20, env=dict(os.environ, QT_QPA_PLATFORM='offscreen'))
        print(result.stdout, end='')
        if result.returncode or f'PASS lease-{case}' not in result.stdout:
            raise SystemExit(1)


def idle(_work, source):
    return source


def bluetooth(work, source):
    mock_singletons(work, {
        'Time': 'signal resumed()',
        'Settings': '''property string cacheDir: ""
                       property QtObject data: QtObject {
                           property QtObject network: QtObject { property bool bluetoothAutoConnect: false }
                       }''',
        'NetworkService': 'property bool wifiEnabled: true',
        'Hardware': '''property QtObject adapter: null
                       property QtObject pairing: null''',
    })
    write(work, 'Helpers/BluetoothUtils.js', (ROOT / 'Helpers/BluetoothUtils.js').read_text())
    write(work, 'Services/Networking/qmldir', 'BluetoothRssi BluetoothRssi.qml\nPairingStub PairingStub.qml\n')
    write(work, 'Services/Networking/BluetoothRssi.qml', '''import QtQuick
QtObject {
    property bool enabled
    property int intervalMs
    property var connectedDevices
}
''')
    write(work, 'Services/Networking/PairingStub.qml', '''import QtQuick
import "../../Mocks"
QtObject {
    property bool running: false
    property var command
    property var stdout
    property var environment
    signal exited()
    function finish() { running = false; exited(); }
    Component.onCompleted: Hardware.pairing = this
}
''')
    source = replace_once(source, 'import qs.Services.System', '')
    source = replace_once(source, 'property BluetoothAdapter adapter: Bluetooth.defaultAdapter',
                          'property QtObject adapter: Hardware.adapter')
    return replace_once(source, 'Process {\n    id: pairingProcess', 'PairingStub {\n    id: pairingProcess')


if __name__ == '__main__':
    cases = {'idle': ('Power/IdleInhibitorService.qml', idle),
             'bluetooth': ('Networking/BluetoothService.qml', bluetooth)}
    for case in sys.argv[1:] or cases:
        run(case, *cases[case])
