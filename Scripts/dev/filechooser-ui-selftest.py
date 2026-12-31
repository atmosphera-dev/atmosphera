#!/usr/bin/env python3
"""Small checks of full-walk fixture input, independent of the UI."""
from datetime import datetime, timezone
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, MagicMock

import filechooser_input
import filechooser_isolation
import xml.etree.ElementTree as ET

from filechooser_icons import grid_artwork_width

append_recent_folder = runpy.run_path(str(Path(__file__).with_name("filechooser-ui-regression.py")))["append_recent_folder"]


suite_seconds = runpy.run_path(str(Path(__file__).with_name("filechooser-ui-regression.py")))["suite_seconds"]


class DoubleClickInputTest(unittest.TestCase):
    def test_one_command_preserves_the_gesture_and_modifiers(self):
        for modifiers in (0, 1, 2, 3):
            argv = ["ydotool", "double-click", "100", "200", "272", str(modifiers)]
            with self.subTest(modifiers=modifiers), patch.object(filechooser_isolation, "checked"):
                routed = filechooser_isolation.input_command(argv)
                self.assertEqual(routed[3:], argv[1:])
                client = MagicMock()
                client.recv.return_value = b"OK\n"
                with patch.object(filechooser_input, "checked"), patch.object(filechooser_input.sys, "argv", routed[2:]), \
                        patch.dict(filechooser_input.os.environ, {"FILECHOOSER_INPUT_SOCKET": "/private/input.sock"}), \
                        patch.object(filechooser_input.socket, "socket") as factory:
                    factory.return_value.__enter__.return_value = client
                    filechooser_input.main()
                client.sendall.assert_called_once_with(f"pointer double-click 100 200 272 {modifiers}\n".encode())


class SuiteBudgetTest(unittest.TestCase):
    def test_only_the_complete_walk_gets_the_new_budget(self):
        self.assertEqual(suite_seconds(*([False] * 8)), 4200)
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


class ArtworkLaneTest(unittest.TestCase):
    def test_layout_snaps_fractional_lanes_with_the_qt_rounding_contract(self):
        for natural, expected in ((151, 151), (151.2, 151), (151.5, 152), (151.8, 152)):
            with self.subTest(natural=natural):
                self.assertEqual(grid_artwork_width({"views": {"tileGeometry": {"artworkWidth": natural}}}), expected)


if __name__ == "__main__":
    unittest.main()
