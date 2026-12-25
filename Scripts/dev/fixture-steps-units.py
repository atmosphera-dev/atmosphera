#!/usr/bin/env python3
"""Check where the step runner puts its fixtures. Needs no shell."""
from pathlib import Path
import tempfile
import unittest

from fixture_steps import FIXTURES, place_fixture


class PlaceFixture(unittest.TestCase):
    def test_a_fixture_reads_the_helpers_of_the_tested_tree(self):
        name = 'tst_widget_setting_value.qml'
        with tempfile.TemporaryDirectory() as folder:
            shell = Path(folder) / 'shell'
            (shell / 'Scripts/dev/fixtures').mkdir(parents=True)
            (shell / 'Scripts/dev/fixtures' / name).write_text('an older fixture')
            placed = place_fixture(shell, name)
            self.assertEqual(placed.read_bytes(), (FIXTURES / name).read_bytes())
            self.assertIn('import "../../../Helpers/WidgetSettingValue.js"', placed.read_text())
            self.assertEqual((placed.parent / '../../../Helpers').resolve(), shell.resolve() / 'Helpers')


if __name__ == '__main__':
    unittest.main()
