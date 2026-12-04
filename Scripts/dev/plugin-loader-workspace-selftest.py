#!/usr/bin/env python3
"""Verify the private preview probe's workspace and loader arguments."""
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from plugin_core_probe import LEGACY_LOADER_ROOT, ROOT, probe_paths_valid, probe_workspaces


class LoaderWorkspaceTest(unittest.TestCase):
    def test_probe_workspaces(self):
        self.assertEqual(probe_workspaces(None, False), (ROOT, ROOT / "tmp"))
        self.assertEqual(probe_workspaces(None, True), (LEGACY_LOADER_ROOT, ROOT / "tmp"))
        profile_path = ROOT / "profile.json"
        workspace = ROOT / "another-workspace"
        with patch("plugin_core_probe.activate_profile", return_value=SimpleNamespace(workspace=workspace)) as activate:
            self.assertEqual(probe_workspaces(profile_path, False), (workspace, workspace / "tmp"))
        activate.assert_called_once_with(profile_path)

    def test_probe_paths_stay_in_the_selected_roots(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            workspace, tmp = root / "legacy", root / "pool" / "tmp"
            source = workspace / "source"
            source.mkdir(parents=True)
            (source / "shell.qml").touch()
            tmp.mkdir(parents=True)
            self.assertTrue(probe_paths_valid(source, workspace / "out", tmp, workspace, tmp))
            for output, temporary in [(root / "out", tmp), (source / "out", tmp),
                                      (workspace / "out", root), (workspace / "out", tmp / "missing")]:
                with self.subTest(output=output, temporary=temporary):
                    self.assertFalse(probe_paths_valid(source, output, temporary, workspace, tmp))
            self.assertFalse(probe_paths_valid(root, workspace / "out", tmp, workspace, tmp))

    def test_loader_forwards_its_selected_workspace(self):
        script_dir = Path(__file__).resolve().parent
        command = runpy.run_path(str(script_dir / "plugin-loader-regression.py"))["surface_host_command"]
        source, output = LEGACY_LOADER_ROOT / "source", LEGACY_LOADER_ROOT / "output"
        expected = [sys.executable, "-B", str(script_dir / "plugin-surface-host-regression.py"),
                    "--source", str(source), "--output", str(output)]
        self.assertEqual(command(source, output, None), [*expected, "--legacy-loader-workspace"])
        profile_path = ROOT / "profile.json"
        self.assertEqual(command(source, output, profile_path), [*expected, "--guest-profile", str(profile_path)])


if __name__ == "__main__":
    unittest.main()
