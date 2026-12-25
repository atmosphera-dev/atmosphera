#!/usr/bin/env python3
"""The reset control breaks exactly the rule that keeps failed work open."""
import importlib.util
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('native', HERE / 'settings-plugin-native-regression.py')
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
GUARD = b'if (result.status !== "failed" && result.refreshState === "current")'
SOURCE = b'  function resetSettings(callback) {\n    %s\n  }\n\n  function next() {\n    ' + GUARD + b' editor.discard();\n  }\n'


class ResetMutation(unittest.TestCase):
    def test_current_source_loses_only_the_guard(self):
        original = (HERE.parents[1] / 'Services/Plugins/PluginInstanceApi.qml').read_bytes()
        changed = native.discard_every_reset(original)
        self.assertEqual(original.count(GUARD) - changed.count(GUARD), 1)
        self.assertEqual(changed.split(), original.replace(GUARD, b'').split())

    def test_layout_does_not_matter(self):
        for gap in (b' ', b'\n          '):
            changed = native.discard_every_reset(SOURCE % (GUARD + gap + b'editor.discard();'))
            self.assertEqual(changed, SOURCE % b'editor.discard();')

    def test_unclear_source_is_refused(self):
        guarded = GUARD + b' editor.discard();'
        for body in (b'', b'editor.discard();', guarded + guarded, GUARD + b' other.discard();'):
            with self.assertRaises(ValueError, msg=body):
                native.discard_every_reset(SOURCE % body)


if __name__ == '__main__':
    unittest.main()
