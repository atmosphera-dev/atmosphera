#!/usr/bin/env python3
"""What the lock proofs share, without a lock or a session; guest only.

Usage: TMPDIR=/guest/disk python Scripts/dev/locker-support-selftest.py
"""
import os
from pathlib import Path
import tempfile
import unittest

from locker_test_support import stage_with_scripts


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


if __name__ == '__main__':
    unittest.main()
