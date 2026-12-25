#!/usr/bin/env python3
"""Compositor setup never deletes text the user wrote.

Run only inside an assigned test VM, with TMPDIR on disk:
  python3 -B Scripts/dev/setup-managed-block-regression.py [--source OTHER_TREE]
Runs the real setup scripts against private config directories. Compositor and
service commands are inert stand-ins.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[2]
ROUTES = {
    'hyprlang': ('atmosphera-hypr-setup', 'hypr/hyprland.conf', '#'),
    'lua': ('atmosphera-hypr-setup', 'hypr/hyprland.lua', '--'),
    'mango': ('atmosphera-mango-setup', 'mango/config.conf', '#'),
}


def markers(route):
    script, _config, comment = ROUTES[route]
    return (f'{comment} >>> Atmosphera (managed by {script}) >>>',
            f'{comment} <<< Atmosphera (managed by {script}) <<<')


def snapshot(directory):
    return {str(path.relative_to(directory)): path.read_bytes()
            for path in directory.rglob('*') if path.is_file()}


class ManagedBlockTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix='managed block ')
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        commands = self.work / 'bin'
        commands.mkdir()
        for name, body in (('systemctl', 'exit 1'), ('Hyprland', 'echo "Hyprland 0.55.0"')):
            (commands / name).write_text(f'#!/bin/sh\n{body}\n')
            (commands / name).chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.work / 'home'), PATH=f'{commands}:{os.environ["PATH"]}')
        for name in ('HYPRLAND_CONFIG', 'HYPRLAND_INSTANCE_SIGNATURE'):
            self.env.pop(name, None)

    def config(self, route, text):
        base = self.work / route
        path = base / ROUTES[route][1]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        self.env['XDG_CONFIG_HOME'] = str(base)
        return base, path

    def setup_route(self, route):
        return subprocess.run(['bash', str(SOURCE / 'Scripts/bash' / ROUTES[route][0])], env=self.env,
                              capture_output=True, text=True, timeout=30)

    def refused(self, route, text, line):
        base, path = self.config(route, text)
        before = snapshot(base)
        result = self.setup_route(route)
        self.assertEqual(snapshot(base), before, 'a refused setup must not write anything')
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(f'{path}:{line}:', result.stderr)

    def test_missing_end_marker_changes_nothing(self):
        for route in ROUTES:
            begin, _end = markers(route)
            with self.subTest(route):
                self.refused(route, f'user one\n{begin}\nold line\nuser two\nuser three\n', 2)

    def test_unfinished_block_before_a_complete_one_changes_nothing(self):
        for route in ROUTES:
            begin, end = markers(route)
            with self.subTest(route):
                self.refused(route, f'{begin}\nold\nuser text\n{begin}\nold\n{end}\nlast\n', 1)

    def test_complete_blocks_are_refreshed_once(self):
        for route in ROUTES:
            begin, end = markers(route)
            with self.subTest(route):
                _base, path = self.config(route, f'user one\n{begin}\nold one\n{end}\nuser two\n{begin}\nold two\n{end}\nuser three\n')
                for _run in range(2):
                    result = self.setup_route(route)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    text = path.read_text()
                    self.assertTrue(text.startswith(f'user one\nuser two\nuser three\n{begin}\n'), text)
                    self.assertTrue(text.endswith(f'{end}\n'), text)
                    self.assertEqual((text.count(begin), text.count(end)), (1, 1))
                    self.assertNotRegex(text, 'old (one|two)')

    def test_config_without_a_block_keeps_every_line(self):
        for route in ROUTES:
            begin, end = markers(route)
            with self.subTest(route):
                _base, path = self.config(route, f'user one\n{end}\nuser two\n')
                result = self.setup_route(route)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(path.read_text().startswith(f'user one\n{end}\nuser two\n{begin}\n'))

    def helper(self, function, path):
        return subprocess.run(['bash', '-euc', 'source "$1"; "$2" "$3" "# begin" "# end"', 'bash',
                               str(SOURCE / 'Scripts/bash/managed-block.sh'), function, str(path)],
                              capture_output=True, text=True, timeout=10)

    def test_helper_functions(self):
        path = self.work / 'a config'
        for function in ('managed_block_check', 'managed_block_strip'):
            self.assertEqual(self.helper(function, path).returncode, 0, 'a missing file has no damaged block')
        path.write_text('a\n# begin\nx\n# end\nb\n')
        self.assertEqual(self.helper('managed_block_check', path).returncode, 0)
        self.assertEqual(path.read_text(), 'a\n# begin\nx\n# end\nb\n')
        self.assertEqual(self.helper('managed_block_strip', path).returncode, 0)
        self.assertEqual(path.read_text(), 'a\nb\n')
        path.write_text('a\n# begin\nb\n')
        for function in ('managed_block_check', 'managed_block_strip'):
            result = self.helper(function, path)
            self.assertEqual(result.returncode, 1)
            self.assertIn(f'{path}:2:', result.stderr)
            self.assertEqual(path.read_text(), 'a\n# begin\nb\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    args, rest = parser.parse_known_args()
    SOURCE = args.source.resolve()
    unittest.main(argv=[sys.argv[0], *rest])
