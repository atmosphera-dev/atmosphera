#!/usr/bin/env python3
"""The held-write cases can still turn off the shell's automatic saves."""
import importlib.util
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('deployment', HERE / 'bindings-deployment-regression.py')
deployment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deployment)


class AutosaveGate(unittest.TestCase):
    def test_current_store_loses_only_its_automatic_saves(self):
        original = (HERE.parents[1] / 'Commons/SettingsStore.qml').read_text().splitlines()
        gated = deployment.without_autosave('\n'.join(original)).splitlines()
        changed = [(before.split(':')[0], after.split(' //')[0]) for before, after in zip(original, gated, strict=True) if before != after]
        self.assertEqual(changed, [('  autoSave', '  autoSave: false')])

    def test_unclear_store_is_refused(self):
        for text in ('', '  autoSaveInterval: 500\n', '  autoSave: false\n', '  autoSave: true\n  autoSave: !readOnly\n'):
            with self.assertRaises(deployment.HarnessBlocked, msg=repr(text)):
                deployment.without_autosave(text)


if __name__ == '__main__':
    unittest.main()
