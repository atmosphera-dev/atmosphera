#!/usr/bin/env python3
"""Which niri configuration dock-pointer-regression.py gives back when it ends."""
import importlib.util
import os
from pathlib import Path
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


if __name__ == '__main__':
    unittest.main()
