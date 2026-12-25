#!/usr/bin/env python3
"""The format and lint tools take every path they are given, or fail. Guest only."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

DEV = Path(__file__).resolve().parent
UNFORMATTED = 'import QtQuick\nItem{width:1}\n'
CLEAN = 'import QtQuick\n\nItem {\n  width: 1\n}\n'
# Rejected by qmllint.sh's own category gate.
INVALID = 'import QtQuick\n\nItem {\n  property int n: 0\n  function ineffective() {\n    n;\n  }\n}\n'


class QmlInputsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='qml-inputs-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, name, text=UNFORMATTED):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def run_bash(self, *argv):
        return subprocess.run(['bash', *map(str, argv)], cwd=self.root, capture_output=True, text=True, timeout=180)

    def collect(self, *paths):
        """Status and files of collect_qml_inputs, called as the tools call it."""
        result = self.run_bash('-c', 'set -euo pipefail; source "$1"; shift\n'
                               'collect_qml_inputs "$@" || exit 7\nprintf "%s\\0" "${QML_INPUTS[@]}"',
                               'collect', DEV / 'qml-inputs.sh', *paths)
        return result.returncode, [name for name in result.stdout.split('\0') if name]

    def test_every_path_is_collected_once(self):
        for name in ('a/One.qml', 'a/deep/Two.qml', 'b/Three.qml', 'b/notes.txt', '.git/Ref.qml'):
            self.write(name)
        self.assertEqual(self.collect(), (0, ['./a/One.qml', './a/deep/Two.qml', './b/Three.qml']))
        self.assertEqual(self.collect('a', 'b'), (0, ['a/One.qml', 'a/deep/Two.qml', 'b/Three.qml']))
        self.assertEqual(self.collect('b/Three.qml', 'a/deep'), (0, ['a/deep/Two.qml', 'b/Three.qml']))
        status, files = self.collect('a', './a/One.qml', self.root / 'a/deep')
        self.assertEqual((status, len(files)), (0, 2))
        (self.root / 'empty').mkdir()
        self.assertEqual(self.collect('empty'), (0, []))

    def test_unusual_names(self):
        names = ['-print.qml', '!.qml', '(x).qml', 'a b.qml', 'two\nlines.qml', 'View*.qml', 'k["$HOME"].qml']
        for name in names:
            self.write(name)
        status, files = self.collect(*names)
        self.assertEqual(status, 0)
        self.assertEqual(sorted(name.removeprefix('./') for name in files), sorted(names))

    def test_an_incomplete_input_fails(self):
        self.write('a/One.qml')
        self.write('closed/Two.qml')
        (self.root / 'link.qml').symlink_to('a/One.qml')
        (self.root / 'linked').symlink_to('a')
        for path in ('missing', 'a/Missing.qml', '', 'link.qml', 'linked', 'linked/', 'linked//', 'linked/.', 'linked/./'):
            with self.subTest(path=path):
                self.assertEqual(self.collect('a', path), (7, []))
                self.assertEqual(self.collect(path, 'a'), (7, []))
        self.assertNotEqual(os.geteuid(), 0, 'root can read every directory; run as the test user')
        (self.root / 'closed').chmod(0)
        self.addCleanup((self.root / 'closed').chmod, 0o700)
        self.assertEqual(self.collect('a', 'closed'), (7, []))

    def test_directories_with_a_trailing_slash(self):
        self.write('a/One.qml')
        for path in ('a/', 'a/.', './', '.'):
            with self.subTest(path=path):
                status, files = self.collect(path)
                self.assertEqual((status, len(files)), (0, 1))

    def test_an_unreadable_file_stops_the_formatter_before_any_change(self):
        first, closed = self.write('a/One.qml'), self.write('b/Two.qml')
        closed.chmod(0)
        for paths in (('a', 'b/Two.qml'), ('a', 'b'), ()):
            with self.subTest(paths=paths):
                self.assertEqual(self.collect(*paths), (7, []))
                result = self.run_bash(DEV / 'qmlfmt.sh', *paths)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Two.qml', result.stderr)
                self.assertEqual(first.read_text(), UNFORMATTED)

    def test_formatter_formats_every_path(self):
        one, two, three = self.write('a/One.qml'), self.write('b/Two.qml'), self.write('Three.qml')
        result = self.run_bash(DEV / 'qmlfmt.sh', 'a', 'b', 'Three.qml')
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in (one, two, three):
            self.assertIn('width: 1', path.read_text())

    def test_formatter_touches_nothing_when_a_path_is_missing(self):
        path = self.write('a/One.qml')
        for paths in (('a', 'missing'), ('missing', 'a')):
            result = self.run_bash(DEV / 'qmlfmt.sh', *paths)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn('Done', result.stdout)
            self.assertNotIn('No QML files found', result.stdout)
            self.assertEqual(path.read_text(), UNFORMATTED)

    def test_formatter_reports_a_file_it_cannot_format(self):
        self.write('a/One.qml')
        self.write('b/Broken.qml', 'import QtQuick\nItem {\n')
        result = self.run_bash(DEV / 'qmlfmt.sh', 'a', 'b')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Broken.qml', result.stderr)
        self.assertNotIn('Done', result.stdout)

    def test_lint_covers_every_path_or_fails(self):
        # qmllint reads .qmllint.ini from the directories above a file.
        shutil.copyfile(DEV.parents[1] / '.qmllint.ini', self.root / '.qmllint.ini')
        self.write('a/One.qml', CLEAN)
        self.write('b/Two.qml', INVALID)
        lint = DEV / 'qmllint.sh'
        result = self.run_bash(lint, 'a')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('qmllint: clean', result.stdout)
        for paths, reason in ((('a', 'b'), 'confusing-expression-statement'), (('a', 'missing'), 'missing'),
                              (('missing', 'a'), 'missing')):
            with self.subTest(paths=paths):
                result = self.run_bash(lint, *paths)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('qmllint: clean', result.stdout)
                self.assertIn(reason, result.stderr)


if __name__ == '__main__':
    unittest.main()
