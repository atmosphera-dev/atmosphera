#!/usr/bin/env python3
"""Keep Awake always has something that works: a Wayland inhibitor or systemd-inhibit.

Guest only. Runs the complete shell in a private headless sway with two outputs:

TMPDIR=<disk workspace>/tmp python3 -B Scripts/dev/idle-inhibitor-regression.py

The Wayland side is read from another client's idle state, the other side from a
stand-in for systemd-inhibit that records its life. COMPOSITOR_SOURCE selects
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

from wayland_filter import HidingDisplay

SPEC = importlib.util.spec_from_file_location('compositor_windows', Path(__file__).with_name('compositor-windows-regression.py'))
WINDOWS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WINDOWS)
eventually = WINDOWS.eventually

OUTPUTS = ('HEADLESS-1', 'HEADLESS-2')
SYSTEMD_INHIBIT = '''#!/usr/bin/env python3
import os, signal, sys
def record(word):
    with open(os.environ['INHIBIT_LOG'], 'a') as log:
        log.write(word + '\\n')
def end(*_):
    record('end')
    sys.exit(0)
signal.signal(signal.SIGTERM, end)
record('start ' + ' '.join(arg for arg in sys.argv[1:] if not arg.startswith('--why')))
signal.pause()
'''
START = 'start --what=idle --mode=block sleep infinity'


class KeepAwake(WINDOWS.SwaySession):
    def setUp(self):
        with patch.dict(os.environ, WLR_HEADLESS_OUTPUTS=str(len(OUTPUTS))):
            super().setUp()
        self.entry = self.tree
        self.calls = self.base / 'inhibit.log'
        self.calls.touch()
        (self.base / 'bin').mkdir()
        (self.base / 'bin/systemd-inhibit').write_text(SYSTEMD_INHIBIT)
        (self.base / 'bin/systemd-inhibit').chmod(0o755)
        self.monitor = self.base / 'client/idle-monitor.qml'
        shutil.copyfile(WINDOWS.ROOT / 'Scripts/dev/fixtures/idle-monitor.qml', self.monitor)
        self.launch(['qs', '-p', str(self.monitor), '--no-color'], 'monitor.log')
        eventually(self.idle, lambda answer: answer == 'true', 'the session goes idle on its own')

    def call(self, config, *arguments, env=None):
        run = subprocess.run(['qs', '-p', str(config), 'ipc', 'call', *arguments], env=env or self.env,
                             capture_output=True, text=True, timeout=WINDOWS.DEADLINE)
        answer = run.stdout.strip()
        # An unknown target exits with 0 too; the shell adds its targets a little after its start.
        return None if run.returncode or answer == 'Target not found.' else answer

    def idle(self):
        return self.call(self.monitor, 'monitor', 'idle')

    def fallback(self):
        return self.calls.read_text().splitlines()

    def running(self):
        """Whether systemd-inhibit runs now."""
        return bool(self.fallback()) and self.fallback()[-1] == START

    def start_shell(self, **extra):
        self.shell_env = dict(self.env, PATH=f"{self.base / 'bin'}:{os.environ['PATH']}", INHIBIT_LOG=str(self.calls),
                              HOME=str(self.base / 'home'), **extra)
        del self.shell_env['SWAYSOCK']
        self.launch(['qs', '-p', str(self.tree), '--no-color'], 'shell.log', self.shell_env)
        self.keep_awake('disable')

    def keep_awake(self, word):
        eventually(lambda: self.call(self.tree, 'idleInhibitor', word, env=self.shell_env), lambda answer: answer is not None,
                   f'the shell takes "{word}"')

    def screens(self, state):
        for name in OUTPUTS:
            self.sway('output', name, state)

    def test_a_visible_window_holds_the_session_and_its_loss_does_not(self):
        self.start_shell()
        self.keep_awake('enable')
        eventually(self.idle, lambda answer: answer == 'false', 'the compositor holds the session awake')
        eventually(self.running, lambda running: not running, 'systemd-inhibit is not needed')

        self.screens('disable')
        eventually(self.running, bool, 'without a window systemd-inhibit takes over')
        self.screens('enable')
        eventually(self.idle, lambda answer: answer == 'false', 'the compositor holds it again')
        eventually(self.running, lambda running: not running, 'and systemd-inhibit ends')

        self.keep_awake('disable')
        eventually(self.idle, lambda answer: answer == 'true', 'the session goes idle again')
        self.assertFalse(self.running())

    def test_a_compositor_without_the_protocol(self):
        display = HidingDisplay(self.base / 'r/filtered', self.base / 'r' / self.env['WAYLAND_DISPLAY'],
                                ['zwp_idle_inhibit_manager_v1'])
        self.addCleanup(display.close)
        self.start_shell(WAYLAND_DISPLAY='filtered')
        self.keep_awake('enable')
        eventually(self.running, bool, 'systemd-inhibit holds the session awake')
        self.assertEqual(self.idle(), 'true')
        self.keep_awake('disable')
        eventually(self.running, lambda running: not running, 'systemd-inhibit ends')
        self.assertEqual(self.fallback(), [START, 'end'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
