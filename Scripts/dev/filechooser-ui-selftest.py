#!/usr/bin/env python3
"""Small checks of full-walk fixture input, independent of the UI."""
from pathlib import Path
import runpy
import unittest

suite_seconds = runpy.run_path(str(Path(__file__).with_name("filechooser-ui-regression.py")))["suite_seconds"]


class SuiteBudgetTest(unittest.TestCase):
    def test_only_the_complete_walk_gets_the_new_budget(self):
        self.assertEqual(suite_seconds(*([False] * 8)), 2400)
        for partition in range(8):
            flags = [False] * 8
            flags[partition] = True
            with self.subTest(partition=partition):
                self.assertEqual(suite_seconds(*flags), 840)



if __name__ == "__main__":
    unittest.main()
