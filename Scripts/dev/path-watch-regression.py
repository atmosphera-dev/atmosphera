#!/usr/bin/env python3
"""Guest-only: a path watch notices every entry that decides where the path leads."""
import json
from pathlib import Path
import runpy
import select
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "python/src"
WATCH = runpy.run_path(str(SOURCE / "path_watch.py"))


class PathWatchTest(unittest.TestCase):
    """An alias leads through gate/.. to cfg, until gate becomes a link into other/."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        for name in ("gate", "cfg", "other/inner", "other/cfg"):
            (self.root / name).mkdir(parents=True)
        (self.root / "cfg/file").write_text("first")
        (self.root / "other/cfg/file").write_text("second")
        self.file, self.folder = self.root / "file", self.root / "folder"
        self.file.symlink_to("gate/../cfg/file")
        self.folder.symlink_to("gate/../cfg")

    def replace_gate(self):
        (self.root / "gate").rmdir()
        (self.root / "gate").symlink_to("other/inner")

    def start(self, *command):
        process = self.enterContext(subprocess.Popen([sys.executable, "-B", *map(str, command)], bufsize=0,
                                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE))
        self.addCleanup(process.kill)
        self.receive(process, "ready")
        return process

    def receive(self, process, expected):
        self.assertTrue(select.select([process.stdout], [], [], 5)[0], f"missing {expected} event")
        self.assertEqual(json.loads(process.stdout.readline()), {"event": expected})

    def stop(self, process):
        process.stdin.close()
        self.assertEqual(process.wait(timeout=5), 0)

    def test_entries_that_decide_the_target(self):
        entries = WATCH["resolution_entries"]
        self.assertEqual(list(entries(self.file)), [self.file, self.root / "gate"])
        self.assertEqual(list(entries(self.root / "cfg/file")), [])
        self.assertEqual(list(entries(self.root / "missing/../cfg/file")), [self.root / "missing"])
        self.assertEqual(list(entries(Path("/../cfg"))), [Path("/")])
        self.replace_gate()
        self.assertEqual(list(entries(self.file)), [self.file, self.root / "gate", self.root / "other/inner"])

    def test_a_folder_before_the_parent_step_is_watched(self):
        for targets in ({"files": {str(self.file): None}, "dirs": {}},
                        {"files": {}, "dirs": {str(self.folder): {"glob": True}}}):
            with self.subTest(targets):
                self.assertIn("gate", WATCH["directory_edges"](targets)[self.root])

    def test_a_file_that_moves_with_the_folder_is_reported(self):
        process = self.start(SOURCE / "path_watch.py", self.file)
        self.replace_gate()
        self.assertEqual(self.file.read_text(), "second")
        self.receive(process, "changed")
        self.stop(process)

    def test_a_searched_folder_that_moves_is_reported(self):
        process = self.start(SOURCE / "inputmethod/watch-binds.py")
        targets = {"files": {}, "dirs": {str(self.folder): {"glob": True, "stamp": WATCH["path_stamp"](self.folder)}}}
        process.stdin.write(json.dumps(targets).encode() + b"\n")
        self.receive(process, "watching")
        self.replace_gate()
        self.receive(process, "changed")
        self.stop(process)


if __name__ == "__main__":
    unittest.main(verbosity=2)
