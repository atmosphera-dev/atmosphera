#!/usr/bin/env python3
"""The close shortcut acts whether or not its log can be written.

Run only inside an assigned test VM, with TMPDIR on disk:
  python3 -B Scripts/dev/close-tab-or-window-regression.py [--script OTHER_TREE/Bindings/close-tab-or-window]
niri and wtype are stand-ins that record their arguments.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / 'Bindings/close-tab-or-window'
COMMAND = '''#!/usr/bin/env python3
import json, os, pathlib, sys
work = pathlib.Path(os.environ['CLOSE_FIXTURE'])
name = pathlib.Path(sys.argv[0]).name
if sys.argv[1:] == ['msg', 'focused-window']:
    # The log can also become unwritable between two messages.
    if os.environ.get('CLOSE_BREAK_LOG'):
        log = pathlib.Path(os.environ['CLOSE_BREAK_LOG'])
        log.unlink(missing_ok=True)
        log.mkdir()
    sys.stdout.write((work / 'window').read_text())
    sys.exit(0)
with (work / 'actions').open('a') as log:
    log.write(json.dumps([name, *sys.argv[1:]]) + '\\n')
sys.exit(int(os.environ.get('CLOSE_ACTION_STATUS', '0')))
'''
CLOSE = ['niri', 'msg', 'action', 'close-window']
CLOSE_TAB = ['wtype', '-M', 'ctrl', 'w', '-m', 'ctrl']
WINDOWS = {
    'tabbed': ('Window ID 1:\n  Title: "$(touch pwned) %s"\n  App ID: "firefox"\n', CLOSE_TAB),
    'single': ('Window ID 2:\n  Title: "x"\n  App ID: "org.gnome.Calculator"\n', CLOSE),
    'none': ('No window is focused.\n', CLOSE),
}


class CloseTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix='close tab ')
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        commands = self.work / 'bin'
        commands.mkdir()
        for name in ('niri', 'wtype'):
            (commands / name).write_text(COMMAND)
            (commands / name).chmod(0o755)
        self.logs = self.work / 'log dir'
        self.logs.mkdir()
        self.log = self.logs / 'atmosphera-close.log'
        self.env = dict(os.environ, CLOSE_FIXTURE=str(self.work), PATH=f'{commands}:{os.environ["PATH"]}',
                        TMPDIR=str(self.logs), XDG_RUNTIME_DIR=str(self.work))

    def acts(self, window, status=0, **changes):
        text, expected = WINDOWS[window]
        (self.work / 'window').write_text(text)
        actions = self.work / 'actions'
        actions.unlink(missing_ok=True)
        env = {key: value for key, value in {**self.env, **changes}.items() if value is not None}
        result = subprocess.run(['bash', str(SCRIPT)], env=env, cwd=self.work, capture_output=True, text=True, timeout=15)
        seen = [json.loads(line) for line in actions.read_text().splitlines()] if actions.exists() else []
        self.assertEqual(seen, [expected], result.stderr)
        self.assertEqual((result.returncode, result.stderr), (status, ''))

    def test_each_window_gets_its_action_and_a_literal_log(self):
        for window in WINDOWS:
            with self.subTest(window):
                self.log.unlink(missing_ok=True)
                self.acts(window)
                self.assertIn('window_info: ' + WINDOWS[window][0].rstrip('\n'), self.log.read_text())
        self.assertFalse((self.work / 'pwned').exists())

    def test_unwritable_log_does_not_stop_the_action(self):
        self.log.mkdir()
        for window in WINDOWS:
            with self.subTest(window):
                self.acts(window)
                self.acts(window, TMPDIR=str(self.work / 'missing'))

    def test_log_lost_while_running_does_not_stop_the_action(self):
        for window in WINDOWS:
            with self.subTest(window):
                self.acts(window, CLOSE_BREAK_LOG=str(self.log))
                self.log.rmdir()

    def test_log_location(self):
        self.acts('single', TMPDIR=None)
        self.assertTrue((self.work / 'atmosphera-close.log').is_file(), 'runtime directory is the fallback')
        self.acts('single', TMPDIR=None, XDG_RUNTIME_DIR=None)
        self.assertIsNone(re.search(r'/tmp\b', SCRIPT.read_text()), 'no fixed shared path')

    def test_failed_action_is_reported(self):
        for window in WINDOWS:
            with self.subTest(window):
                self.acts(window, status=7, CLOSE_ACTION_STATUS='7')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--script', type=Path, default=SCRIPT)
    args, rest = parser.parse_known_args()
    SCRIPT = args.script.resolve()
    unittest.main(argv=[sys.argv[0], *rest])
