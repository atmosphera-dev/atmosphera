#!/usr/bin/env python3
"""What dock-pointer-regression.py gives niri back when it ends."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location('dock_pointer', Path(__file__).with_name('dock-pointer-regression.py'))
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class OwnNiriConfigTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])))
        self.env = dict(HOME=str(self.root / 'home'))

    def config(self, path):
        config = self.root / path
        config.parent.mkdir(parents=True, exist_ok=True)
        config.touch()
        return config

    def test_the_most_explicit_one_wins(self):
        home = self.config('home/.config/niri/config.kdl')
        self.assertEqual(runner.own_niri_config(None, self.env), home)
        self.assertEqual(runner.own_niri_config(None, dict(self.env, XDG_CONFIG_HOME='', NIRI_CONFIG='')), home)
        self.env['XDG_CONFIG_HOME'] = str(self.root / 'xdg')
        xdg = self.config('xdg/niri/config.kdl')
        self.assertEqual(runner.own_niri_config(None, self.env), xdg)
        self.env['NIRI_CONFIG'] = str(self.config('variable.kdl'))
        self.assertEqual(runner.own_niri_config(None, self.env), self.root / 'variable.kdl')
        self.assertEqual(runner.own_niri_config(self.config('option.kdl'), self.env), self.root / 'option.kdl')

    def test_a_missing_one_is_refused_instead_of_taking_another(self):
        with self.assertRaisesRegex(FileNotFoundError, r'home/\.config/niri/config\.kdl; name it with --niri-config'):
            runner.own_niri_config(None, self.env)
        self.config('home/.config/niri/config.kdl')
        for named, more in ((self.root / 'gone.kdl', {}), (None, dict(NIRI_CONFIG=str(self.root / 'gone.kdl'))),
                            (None, dict(XDG_CONFIG_HOME=str(self.root / 'gone')))):
            with self.subTest(named=named, more=more), self.assertRaisesRegex(FileNotFoundError, 'gone'):
                runner.own_niri_config(named, dict(self.env, **more))


class RestoreTest(unittest.TestCase):
    COMMANDS = ['niri msg output DP-1 scale 1.5', 'niri msg output DP-2 scale 2.0',
                'niri msg action load-config-file --path /own/config.kdl']

    def restore(self, *errors):
        tried = []

        def run(command):
            tried.append(' '.join(command))
            error = errors[len(tried) - 1] if len(tried) <= len(errors) else None
            if error:
                raise error
        return tried, runner.restore({'DP-1': 1.5, 'DP-2': 2.0}, Path('/own/config.kdl'), run)

    def test_the_scales_and_then_the_configuration(self):
        self.assertEqual(self.restore(), (self.COMMANDS, []))

    def test_each_is_attempted_and_every_failure_is_returned(self):
        errors = (subprocess.CalledProcessError(1, 'niri', stderr='no such output\n'), subprocess.TimeoutExpired('niri', 30),
                  FileNotFoundError('no niri'))
        tried, failures = self.restore(*errors)
        self.assertEqual(tried, self.COMMANDS)
        self.assertEqual([failure.split(': ')[0] for failure in failures], self.COMMANDS)
        for failure, reason in zip(failures, ('no such output', 'timed out', 'no niri'), strict=True):
            self.assertIn(reason, failure)
        tried, failures = self.restore(errors[0])
        self.assertEqual((tried, len(failures)), (self.COMMANDS, 1))


if __name__ == '__main__':
    unittest.main()
