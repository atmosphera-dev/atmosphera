#!/usr/bin/env python3
"""Regression cases for the shell and plugin lease-owner lint."""
import json
from pathlib import Path
import shlex
import tempfile
import unittest

from lease_owner_lint import LaunchWord, findings, normalize_launcher, scan


class LeaseOwnerLintTest(unittest.TestCase):
    def test_direct_operations(self):
        cases = (
            (".qml", "adapter /* nothing */ . discovering = true", "discovering"),
            (".qml", "BluetoothAdapter { discovering: true }", "discovering"),
            (".qml", "Binding { target: adapter; property: 'discovering'; value: true }", "discovering"),
            (".mjs", "adapter['discovering'] ||= true", "discovering"),
            (".js", "bus.call('StartDiscovery')", "StartDiscovery"),
            (".qml", "bus.call('StopDiscovery')", "StopDiscovery"),
            (".qml", "DBusInterface { iface: 'org.freedesktop.ScreenSaver'; onConnectedChanged: call('Inhibit', []) }", "Inhibit"),
            (".sh", "gdbus call --method org.freedesktop.ScreenSaver.UnInhibit 77", "ScreenSaver"),
            (".py", "subprocess.Popen(['/usr/bin/systemd-inhibit', 'sleep', 'infinity'])", "systemd-inhibit"),
            (".qml", "Process { command: ['env', 'wlsunset', '-T', '6000'] }", "wlsunset"),
            (".js", "shell('exec /usr/bin/wlsunset -t 2200')", "wlsunset"),
            (".service", "ExecStart=/usr/bin/wlsunset -t 2200", "wlsunset"),
        )
        for suffix, source, name in cases:
            with self.subTest(source=source):
                self.assertTrue(any(line == 2 and name in message for line, message in
                                    findings(Path('Bypass' + suffix), '\n' + source)))

    def test_reads_and_probes(self):
        source = '''
            // bus.call('StartDiscovery'); adapter.discovering = true
            readonly property bool scanning: adapter.discovering
            readonly property bool active: adapter.discovering === true
            property string notice: "wlsunset not available, cannot toggle night light"
            property var probe: ["sh", "-c", "command -v wlsunset"]
            property var anotherProbe: ["which", "systemd-inhibit"]
        '''
        self.assertEqual(findings(Path('View.qml'), source), [])
        self.assertEqual(findings(Path('probe.sh'), 'command -v wlsunset\n'), [])
        self.assertEqual(findings(Path('probe.py'), 'shutil.which("wlsunset")\n'), [])
        self.assertEqual(findings(Path('logind.py'), 'manager.Inhibit("sleep", "app", "reason", "delay")\n'), [])
        self.assertTrue(findings(Path('Bypass.qml'),
                                 '''Process { command: ["sh", "-c", "command -v wlsunset; wlsunset"] }'''))

    def test_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            owner = Path('Services/Networking/BluetoothService.qml')
            for relative in (owner, Path('Scripts/dev/fixtures/Discovery.qml'), Path('plugin/Blue.mjs')):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('adapter.discovering = true\n')
            self.assertEqual([path for path, _, _ in scan(root, shell=True)], [Path('plugin/Blue.mjs')])
            self.assertEqual(len(scan(root, shell=False)), 3)
            (root / owner).write_text('Process { command: ["wlsunset"] }\n')
            self.assertIn(owner, [path for path, _, _ in scan(root, shell=True)])

    def test_command_context(self):
        cases = (
            ('.qml', 'property string toolName: "wlsunset"', False),
            ('.qml', 'Process { command: ["pkill", "-x", "wlsunset"] }', False),
            ('.qml', 'Process { command: ["/usr/bin/which", "wlsunset"] }', False),
            ('.qml', 'Process { command: ["/usr/bin/env", "/usr/bin/which", "wlsunset"] }', False),
            ('.qml', 'Process { command: ["sh", "-c", "/usr/bin/which wlsunset"] }', False),
            ('.qml', 'Process { command: ["sh", "-c", "wlsunset"] }', True),
            ('.qml', 'Process { command: ["wlsunset"] }', True),
            ('.qml', 'var command = ["/usr/bin/env", "MODE=night", "/usr/bin/wlsunset"]', True),
            ('.py', 'subprocess.run("/usr/bin/wlsunset")', True),
            ('.py', 'logger.info("wlsunset")', False),
        )
        for suffix, source, rejected in cases:
            with self.subTest(source=source):
                self.assertEqual(bool(findings(Path('OutsideOwner' + suffix), source)), rejected)

    def test_discovering_colon_context(self):
        cases = (
            ('.qml', 'Item { readonly property bool discovering: adapter.discovering }', False),
            ('.qml', 'Item { property bool discovering: adapter.discovering; BluetoothAdapter { discovering: true } }', True),
            ('.qml', 'property bool scanning: available ? adapter.discovering : false', False),
            ('.js', 'const flag = enabled ? online ? adapter?.discovering : false : other.discovering;', False),
            ('.qml', 'BluetoothAdapter { discovering: adapter.ready ?? true }', True),
            ('.js', 'flag ? (adapter.discovering = true) : false', True),
        )
        for suffix, source, rejected in cases:
            with self.subTest(source=source):
                self.assertEqual(bool(findings(Path('OutsideOwner' + suffix), source)), rejected)

    def test_normalize_launcher_selects_executable_and_preserves_arguments(self):
        vector = ['env', '--unset=WAYLAND_DISPLAY', 'NAME=value', 'nohup', 'setsid', '-fw', '--',
                  '/usr/bin/systemd-inhibit', '--what', 'handle-lid-switch', 'wlsunset']
        words = [LaunchWord(value, offset) for offset, value in enumerate(vector)]
        self.assertEqual(list(normalize_launcher(words)), [(7, 'systemd-inhibit', vector[8:])])

    def test_wrapped_commands_in_every_format(self):
        cases = (
            (['setsid', '-f', 'systemd-inhibit', '--what=idle', 'sleep', 'infinity'], True),
            (['/usr/bin/nohup', '/usr/bin/setsid', '-fw', '--', '/usr/bin/systemd-inhibit', '--what', 'idle', 'sleep'], True),
            (['env', '-u', 'wlsunset', '--chdir=/home', 'MODE=night', 'nohup', 'setsid', '--wait', 'wlsunset'], True),
            (['env', '-S', 'nohup setsid -f wlsunset'], True),
            (['exec', '-a', 'alias', '/usr/bin/bash', '-o', 'pipefail', '-lc', 'command -v wlsunset; setsid -f wlsunset'], True),
            (['nohup', 'setsid', '-f', 'systemd-inhibit', '--what=handle-lid-switch', 'sleep', 'infinity'], False),
            (['/usr/bin/setsid', '-f', '/usr/bin/which', 'wlsunset'], False),
            (['command', '-v', 'wlsunset'], False),
            (['env', '--unset', 'wlsunset', '/usr/bin/printf', 'wlsunset'], False),
            (['nohup', 'sh', '-c', 'printf "%s;" wlsunset'], False),
            (['nohup', 'sh', '-c', 'systemd-inhibit --what=handle-lid-switch sleep infinity'], False),
        )
        for argv, rejected in cases:
            for suffix, source in (
                ('.sh', shlex.join(argv)),
                ('.qml', f'Process {{ command: {json.dumps(argv)} }}'),
                ('.py', f'subprocess.Popen({argv!r})'),
            ):
                with self.subTest(suffix=suffix, argv=argv):
                    errors = findings(Path('OutsideOwner' + suffix), source)
                    self.assertEqual(bool(errors), rejected, errors)

    def test_shell_command_expansions(self):
        cases = (
            (r'''printf '%s' "$(wlsunset)"''', True),
            (r'''printf '%s' "`nohup setsid -f wlsunset`"''', True),
            (r'''printf '%s' "$(printf '%s' "$(setsid -f systemd-inhibit --what=idle sleep)")"''', True),
            (r'''printf '%s' $(setsid -f wlsunset)''', True),
            (r'''printf '%s' "$(setsid -f systemd-inhibit --what=handle-lid-switch sleep)"''', False),
            (r'''printf '%s' '$(wlsunset)' '`wlsunset`' "\$(wlsunset)" "\`wlsunset\`"''', False),
            (r'''printf '%s' "$((wlsunset + 1))"''', False),
        )
        for script, rejected in cases:
            for suffix, source in (('.sh', script), ('.qml', f'command: {json.dumps(["sh", "-c", script])}')):
                with self.subTest(suffix=suffix, script=script):
                    errors = findings(Path('OutsideOwner' + suffix), source)
                    self.assertEqual(bool(errors), rejected, errors)

    def test_systemd_inhibit_resources(self):
        cases = (
            ('.qml', 'command: ["systemd-inhibit", "--what=handle-lid-switch", "sleep", "infinity"]', False),
            ('.qml', 'command: ["systemd-inhibit", "--what=idle", "sleep", "infinity"]', True),
            ('.qml', 'command: ["/usr/bin/systemd-inhibit", "--what", "sleep:idle", "sleep", "infinity"]', True),
            ('.qml', 'command: ["systemd-inhibit", "--what", "sleep:handle-lid-switch", "sleep", "infinity"]', False),
            ('.sh', 'exec systemd-inhibit --what=handle-lid-switch sleep infinity', False),
            ('.sh', 'exec systemd-inhibit --what "shutdown:idle:sleep" sleep infinity', True),
            ('.sh', 'systemd-inhibit --what=handle-lid-switch sleep infinity; systemd-inhibit --what=idle sleep infinity', True),
            ('.service', 'ExecStart=/usr/bin/systemd-inhibit --what=handle-lid-switch sleep infinity', False),
            ('.py', 'subprocess.run(["systemd-inhibit", "--what=sleep", "sleep", "infinity"])', False),
            ('.qml', 'command: ["sh", "-c", "systemd-inhibit --what=handle-lid-switch sleep infinity"]', False),
            ('.qml', 'command: ["sh", "-c", "systemd-inhibit --what=idle sleep infinity"]', True),
            ('.qml', 'command: ["sh", "-c", "systemd-inhibit sleep infinity"]', True),
            ('.sh', 'systemd-inhibit --list', False),
            ('.sh', 'systemd-inhibit sleep infinity', True),
        )
        for suffix, source, rejected in cases:
            with self.subTest(source=source):
                errors = findings(Path('OutsideOwner' + suffix), source)
                self.assertEqual(bool(errors), rejected, errors)


if __name__ == '__main__':
    unittest.main()
