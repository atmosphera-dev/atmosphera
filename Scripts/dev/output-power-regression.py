#!/usr/bin/env python3
"""Screen power of the generic Wayland backends (Labwc and ext-workspace).

Guest only. Runs both backends in a private headless sway with two outputs. What
the outputs do is read back from sway, never from the shell:

TMPDIR=<disk workspace>/tmp python3 -B Scripts/dev/output-power-regression.py

Needs qs, sway, swaymsg, wlopm, node and dbus-run-session. COMPOSITOR_SOURCE selects
another source tree and COMPOSITOR_EVIDENCE a folder for the logs, as in
compositor-windows-regression.py.
"""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('compositor_windows', Path(__file__).with_name('compositor-windows-regression.py'))
WINDOWS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WINDOWS)
eventually = WINDOWS.eventually

ON, OFF = [('HEADLESS-1', True, True), ('HEADLESS-2', True, True)], [('HEADLESS-1', True, False), ('HEADLESS-2', True, False)]
MISSING = 'wlopm is not installed'
BACKENDS = ('labwc', 'generic')
# Records its arguments, and is slow to turn the screens off.
SLOW = '''#!/bin/sh
echo "start $*" >> "$POWER_LOG"
[ "$1" = --off ] && sleep 1
"$REAL_WLOPM" "$@"
status=$?
echo "end $*" >> "$POWER_LOG"
exit $status
'''


UNITS = r'''
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const scope = {};
vm.createContext(scope);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8').replace('.pragma library', ''), scope);
const good = {success: true, exitCode: 0}, missing = {success: false, exitCode: 127, stderr: 'timeout: no such file'};
const refused = {success: false, exitCode: 1, stderr: 'no protocol\n', error: 'Child failed'};
const lost = {success: false, exitCode: null, stderr: '', error: 'Child failed to start'};

assert.equal(scope.command(false).join(' '), 'timeout 5 wlopm --off *');
assert.equal(scope.command(true).join(' '), 'timeout 5 wlopm --on *');
assert.equal(scope.failure(true, good), '');
assert.match(scope.failure(false, missing), /wlopm is not installed/);
assert.equal(scope.failure(false, refused), 'Could not turn off the screens: no protocol');
assert.equal(scope.failure(true, lost), 'Could not turn on the screens: Child failed to start');

const running = [], started = [], warnings = [];
const power = scope.create((on, done) => { started.push(on); running.push(done); }, message => warnings.push(message));
const end = result => running.shift()(result);
for (const on of [false, true, false, true])
    power.request(on);
assert.deepEqual(started, [false]);
end(good);
assert.deepEqual(started, [false, true]);
end(good);
assert.deepEqual([started.length, running.length, warnings.length], [2, 0, 0]);
for (const result of [missing, missing, refused, refused]) {
    power.request(false);
    end(result);
}
assert.deepEqual(warnings.map(text => /not installed/.test(text)), [true, false, false]);
'''


class Requests(unittest.TestCase):
    def test_order_and_warnings(self):
        subprocess.run(['node', '-e', UNITS, str(WINDOWS.SOURCE / 'Helpers/OutputPower.js')], check=True, timeout=60)


class OutputPower(WINDOWS.SwaySession):
    def setUp(self):
        with patch.dict(os.environ, WLR_HEADLESS_OUTPUTS='2'):
            super().setUp()
        self.entry = self.tree / 'output-power.qml'
        shutil.copyfile(WINDOWS.ROOT / 'Scripts/dev/fixtures/output-power.qml', self.entry)
        self.log = self.base / 'shell.log'
        eventually(self.outputs, lambda rows: rows == ON, 'both screens start on')

    def outputs(self):
        return sorted((row['name'], row['active'], row['power']) for row in self.sway('-t', 'get_outputs'))

    def power(self, backend, states):
        run = subprocess.run(['qs', '-p', str(self.entry), 'ipc', 'call', 'power', 'set', backend, states],
                             env=self.env, capture_output=True, text=True, timeout=WINDOWS.DEADLINE)
        return run.stdout.strip()

    def start(self, **extra):
        env = dict(self.env, **extra)
        del env['SWAYSOCK']  # The generic backends must not need sway's own IPC.
        self.launch(['qs', '-p', str(self.entry), '--no-color'], 'shell.log', env)
        # A request to turn on screens that are on changes nothing.
        eventually(lambda: self.power('labwc', 'on'), lambda answer: answer == 'sent', 'the shell answers')

    def warnings(self):
        return self.log.read_text().count(MISSING)

    def test_every_screen_goes_off_and_on(self):
        self.start()
        for backend in BACKENDS:
            self.assertEqual(self.power(backend, 'off'), 'sent')
            eventually(self.outputs, lambda rows: rows == OFF, f'{backend}: every screen off, none disabled')
            self.assertEqual(self.power(backend, 'on'), 'sent')
            eventually(self.outputs, lambda rows: rows == ON, f'{backend}: every screen on')
        self.assertEqual(self.warnings(), 0)

    def programs(self, wlopm=None):
        """A PATH with everything installed but wlopm, or with a stand-in for it."""
        folder = self.base / 'bin'
        folder.mkdir()
        for directory in reversed(os.environ['PATH'].split(':')):
            for program in Path(directory).glob('*'):
                link = folder / program.name
                link.unlink(missing_ok=True)
                link.symlink_to(program)
        (folder / 'wlopm').unlink(missing_ok=True)
        if wlopm:
            (folder / 'wlopm').write_text(wlopm)
            (folder / 'wlopm').chmod(0o755)
        return str(folder)

    def test_the_last_request_wins(self):
        calls = self.base / 'power.log'
        self.start(PATH=self.programs(SLOW), POWER_LOG=str(calls), REAL_WLOPM=shutil.which('wlopm'))
        first = ['start --on *', 'end --on *']
        eventually(lambda: calls.read_text().splitlines() if calls.exists() else [], lambda rows: rows == first, 'the start request ends')
        self.assertEqual(self.power('labwc', 'off on off on'), 'sent')
        expected = first + ['start --off *', 'end --off *'] + first
        eventually(lambda: calls.read_text().splitlines(), lambda rows: rows == expected, 'one command at a time, the last request last')
        self.assertEqual(self.outputs(), ON)

    def test_without_wlopm_the_screens_stay_as_they_are(self):
        self.start(PATH=self.programs())
        eventually(self.warnings, lambda count: count == 1, 'the missing program is named')
        self.power('labwc', 'off')
        self.power('labwc', 'on')
        # The other backend's own warning shows that the requests before it were handled.
        self.power('generic', 'off')
        eventually(self.warnings, lambda count: count == 2, 'the other backend names it too')
        self.assertEqual(self.outputs(), ON)
        for backend in ('LabwcService', 'ExtWorkspaceSe'):  # The log cuts names at 14 characters.
            self.assertEqual(sum(MISSING in line and backend in line for line in self.log.read_text().splitlines()), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
