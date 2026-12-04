#!/usr/bin/env python3
"""Exercise workspace fixture shutdown without spawning Quickshell."""

import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch


SPEC = importlib.util.spec_from_file_location(
    "workspace_regression", Path(__file__).with_name("wallpaper-workspaces-regression.py")
)
regression = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(regression)


class WorkspaceLifetimeTest(unittest.TestCase):
    def check_shutdown(self, stop_timeout):
        with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"]) as directory:
            work = Path(directory)
            child = MagicMock()
            child.poll.return_value = None
            child.__enter__.return_value = child
            child.__exit__.side_effect = lambda *_: child.wait()
            child.wait.side_effect = subprocess.TimeoutExpired("fixture exit", 155)

            enabled = False

            def ipc(command, **kwargs):
                nonlocal enabled
                method = command[-1]
                if method == "stop" and stop_timeout:
                    raise subprocess.TimeoutExpired("fixture IPC", kwargs["timeout"])
                if method == "configure":
                    enabled = True
                output = '{"ready":true,"niri":false,"enabled":%s,"shift":0}' % str(enabled).lower()
                return subprocess.CompletedProcess(command, 0, stdout=output)

            with patch.object(regression.subprocess, "Popen", return_value=child), \
                    patch.object(regression.subprocess, "run", side_effect=ipc):
                with self.assertRaises(subprocess.TimeoutExpired) as failure:
                    regression.run(work / "fixture.qml", work, {}, None)
                self.assertEqual(failure.exception.cmd, "fixture IPC" if stop_timeout else "fixture exit")
                if stop_timeout:
                    child.wait.assert_not_called()
                else:
                    child.wait.assert_called_once_with(timeout=155)

    def test_ipc_timeout_does_not_join_without_deadline(self):
        self.check_shutdown(True)

    def test_wait_timeout_does_not_join_again_without_deadline(self):
        self.check_shutdown(False)


if __name__ == "__main__":
    unittest.main()
