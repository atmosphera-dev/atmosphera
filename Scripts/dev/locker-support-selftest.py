#!/usr/bin/env python3
"""What the lock proofs share, without a lock or a session; guest only.

Usage: TMPDIR=/guest/disk python Scripts/dev/locker-support-selftest.py
"""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from locker_test_support import shell_reply, stage_with_scripts


class Support(unittest.TestCase):
    def test_scripts_follow_their_imports(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])))
        source, shell = work / 'source', work / 'shell'
        for name, text in {
                'Services/Lock.qml': 'import QtQuick\nimport "../Helpers/A.js" as A\nimport "../Helpers/Fake.js" as F\nItem {}\n',
                'Helpers/A.js': '.pragma library\n.import "B.js" as B\n',
                'Helpers/B.js': '.pragma library\n.import "A.js" as A\n',
                'Helpers/Fake.js': 'the real one\n', 'Helpers/Unused.js': ''}.items():
            (source / name).parent.mkdir(parents=True, exist_ok=True)
            (source / name).write_text(text)
        staged = stage_with_scripts(source, shell, 'Services/Lock.qml', stand_ins=['Helpers/Fake.js'])
        self.assertEqual(staged, ['Helpers/A.js', 'Helpers/B.js', 'Services/Lock.qml'])
        self.assertEqual(sorted(str(path.relative_to(shell)) for path in shell.rglob('*') if path.is_file()), staged)
        self.assertEqual((shell / 'Helpers/A.js').read_text(), (source / 'Helpers/A.js').read_text())

    def test_a_shell_that_is_still_loading_has_no_answer_yet(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=os.environ['TMPDIR'])))
        shell = work / 'qs'
        env = dict(os.environ, PATH=f'{work}:{os.environ["PATH"]}')
        for script, reply in (('echo " $5 $6 "', 'state all'), ('exec sleep 600', None), ('echo no such target; exit 1', None)):
            shell.write_text('#!/bin/sh\n' + script + '\n')
            shell.chmod(0o755)
            with self.subTest(script), patch.dict(os.environ, PATH=env['PATH']):
                self.assertEqual(shell_reply('/shell.qml', 'state', 'all', env=env, timeout=1), reply)


if __name__ == '__main__':
    unittest.main()
