#!/usr/bin/env python3
"""Verify source-copy boundaries without starting a Quickshell process."""

import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import plugin_core_probe as probe


class ShellCopyTests(unittest.TestCase):
    def check_copy(self, nested):
        with tempfile.TemporaryDirectory(prefix="copy-boundary-") as scratch:
            root = Path(scratch)
            source = root / "source"
            (source / "scratch").mkdir(parents=True)
            (source / ".git").mkdir()
            (source / "shell.qml").write_text("shell input")
            (source / "scratch" / "keep").write_text("sibling input")
            work = (source / "scratch" if nested else root) / "run"
            work.mkdir()
            output = root / "output"
            output.mkdir()
            fixture = root / "probe.qml"
            fixture.write_text("probe input")
            real_copytree = shutil.copytree

            def bounded_copy(src, dst, *args, **kwargs):
                if src == source and nested:
                    # Fail before unbounded recursive copying on the old runner.
                    self.assertIn(work.name, kwargs["ignore"](work.parent, [work.name, "keep"]))
                return real_copytree(src, dst, *args, **kwargs)

            with patch.object(probe, "FIXTURES", root), \
                 patch.object(shutil, "copytree", side_effect=bounded_copy), \
                 patch.object(probe.subprocess, "run", return_value=SimpleNamespace(returncode=0)):
                status, _ = probe.run_probe(source, work, output, fixture.name, {})

            self.assertEqual(status, 0)
            shell = work / "shell"
            self.assertEqual((shell / "shell.qml").read_text(), "shell input")
            self.assertEqual((shell / "scratch" / "keep").read_text(), "sibling input")
            self.assertFalse((shell / "scratch" / "run").exists())
            self.assertFalse((shell / ".git").exists())

    def test_nested(self):
        self.check_copy(nested=True)

    def test_siblings(self):
        self.check_copy(nested=False)


if __name__ == "__main__":
    unittest.main()
