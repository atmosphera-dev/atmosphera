#!/usr/bin/env python3
"""Small checks of full-walk fixture input, independent of the UI."""
from datetime import datetime, timezone
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
import xml.etree.ElementTree as ET


append_recent_folder = runpy.run_path(str(Path(__file__).with_name("filechooser-ui-regression.py")))["append_recent_folder"]


suite_seconds = runpy.run_path(str(Path(__file__).with_name("filechooser-ui-regression.py")))["suite_seconds"]


class SuiteBudgetTest(unittest.TestCase):
    def test_only_the_complete_walk_gets_the_new_budget(self):
        self.assertEqual(suite_seconds(*([False] * 8)), 2400)
        for partition in range(8):
            flags = [False] * 8
            flags[partition] = True
            with self.subTest(partition=partition):
                self.assertEqual(suite_seconds(*flags), 840)



class RecentFixtureTest(unittest.TestCase):
    def test_insertion_keeps_existing_entries_and_uses_interaction_time(self):
        with TemporaryDirectory() as directory:
            xbel = Path(directory) / "recently-used.xbel"
            xbel.write_text('<xbel><bookmark href="file:///old" modified="2026-01-01T00:00:00Z"/></xbel>')
            folder = Path(directory) / "Recent & new"
            modified = datetime(2026, 12, 30, 21, 0, 0, tzinfo=timezone.utc)
            append_recent_folder(xbel, folder, modified)
            entries = ET.parse(xbel).getroot().findall("bookmark")
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0].get("href"), "file:///old")
            self.assertEqual(entries[1].get("href"), folder.as_uri())
            self.assertEqual(datetime.fromisoformat(entries[1].get("modified")), modified)




if __name__ == "__main__":
    unittest.main()
