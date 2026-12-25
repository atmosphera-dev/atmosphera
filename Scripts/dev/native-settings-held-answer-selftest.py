#!/usr/bin/env python3
"""Which answers prove that the GUI ran while a native write was held."""
import importlib.util
import json
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('controls', Path(__file__).with_name('native-settings-controls-selftest.py'))
controls = importlib.util.module_from_spec(spec)
spec.loader.exec_module(controls)


class HeldAnswer(unittest.TestCase):
    def test_answer_to_this_request_counts(self):
        self.assertTrue(controls.held_answer(json.dumps(dict(request='now', pending=True, value=1.25)) + '\n', 'now'))

    def test_other_answers_do_not(self):
        good = dict(request='now', pending=True, value=1.25)
        for wrong in (dict(good, request='earlier'), dict(good, request=''), dict(good, pending=False), dict(good, value=1), {}):
            self.assertFalse(controls.held_answer(json.dumps(wrong), 'now'), wrong)
        self.assertFalse(controls.held_answer(json.dumps(dict(good, request='')), ''))
        self.assertFalse(controls.held_answer('NATIVE_IO: HELD_GUI_PASS', 'now'))
        self.assertFalse(controls.held_answer('', 'now'))


if __name__ == '__main__':
    unittest.main()
