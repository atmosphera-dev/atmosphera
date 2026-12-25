#!/usr/bin/env python3
"""Which injector files the real-input canary accepts, for any work root."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('input_regression', Path(__file__).with_name('plugin-settings-input-regression.py'))
canary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(canary)


class InjectorAdmission(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name).resolve()

    def executable(self, name, mode=0o755):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('#!/bin/sh\n')
        path.chmod(mode)
        return path

    def test_every_work_root_admits_its_own_injector(self):
        for root in ('first/work', 'second/other-root'):
            injector = self.executable(root + '/bin/injector')
            self.assertEqual(canary.admitted_injector(injector, self.base / root), injector)

    def test_link_inside_the_root_gives_the_real_file(self):
        injector = self.executable('work/bin/injector')
        link = self.base / 'work/link'
        link.symlink_to(injector)
        self.assertEqual(canary.admitted_injector(link, self.base / 'work'), injector)

    def test_files_outside_the_root_are_refused(self):
        root = self.base / 'work'
        outside = self.executable('work-other/injector')
        self.executable('work/injector')
        link = root / 'escape'
        link.symlink_to(outside)
        for path in (outside, link, root / '../work-other/injector', root):
            self.assertIsNone(canary.admitted_injector(path, root), path)

    def test_missing_or_plain_files_are_refused(self):
        root = self.base / 'work'
        self.assertIsNone(canary.admitted_injector(self.executable('work/plain', 0o644), root))
        self.assertIsNone(canary.admitted_injector(root / 'missing', root))


if __name__ == '__main__':
    unittest.main()
