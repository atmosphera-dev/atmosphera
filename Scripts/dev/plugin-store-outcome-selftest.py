#!/usr/bin/env python3
"""Exercise the installed worker protocol with isolated disk-backed fixtures."""
import json
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


WORKER = Path(__file__).resolve().parents[1] / "python/plugin-install-store.py"


def import_worker():
    spec = importlib.util.spec_from_file_location("plugin_install_store", WORKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StoreOutcomeTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="plugin-store-outcomes-")
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.root = self.work / "installed"
        self.catalog = self.work / "catalog"
        self.payload = self.catalog / "example"
        self.payload.mkdir(parents=True)
        self.url = self.catalog.as_uri()

    def worker(self, action, *args, env=None):
        child = subprocess.run([sys.executable, "-B", str(WORKER), action, str(self.root), *args],
                               env=env, capture_output=True, text=True, timeout=20, check=False)
        self.assertEqual(child.stderr, "")
        self.assertEqual(len(child.stdout.splitlines()), 1)
        receipt = json.loads(child.stdout)
        self.assertEqual(receipt["v"], 1)
        self.assertEqual(receipt["ok"], child.returncode == 0)
        self.assertIsInstance(receipt["detail"], str)
        return receipt

    def failure(self, action, code, phase, *args, env=None):
        receipt = self.worker(action, *args, env=env)
        self.assertIs(receipt["ok"], False)
        self.assertEqual((receipt["code"], receipt["phase"]), (code, phase))
        self.assertNotIn("value", receipt)
        return receipt["detail"]

    def test_catalog_invalid_is_distinct_from_invalid_source(self):
        self.failure("catalog", "source-rejected", "acquire", "ext::not-a-transport")
        self.failure("catalog", "catalog-invalid", "catalog", self.url)
        registry = self.catalog / "registry.json"
        for raw in ["{", '{"plugins": {}}', '{"plugins": [null]}',
                    '{"plugins": [{"id": "bad/id", "version": "1.0.0"}]}',
                    '{"plugins": [{"id": "example", "version": "1"}, {"id": "example", "version": "1"}]}']:
            with self.subTest(raw=raw):
                registry.write_text(raw)
                self.failure("catalog", "catalog-invalid", "catalog", self.url)
        registry.write_text('{"plugins": []}')
        receipt = self.worker("catalog", self.url)
        self.assertIs(receipt["ok"], True)
        self.assertEqual(receipt["value"], {"plugins": []})

    def test_failed_git_diagnostic_stays_in_detail(self):
        tools = self.work / "bin"
        tools.mkdir()
        git = tools / "git"
        git.write_text("#!/bin/sh\nprintf '%s\\n' 'git-diagnostic-sentinel' >&2\nexit 128\n")
        git.chmod(0o700)
        detail = self.failure("catalog", "source-unreachable", "acquire", "https://example.invalid/plugins",
                              env=dict(os.environ, PATH=str(tools)))
        self.assertIn("git-diagnostic-sentinel", detail)

    def test_bad_payload_and_filesystem_do_not_share_a_code(self):
        self.failure("stage", "payload-invalid", "stage", "example", self.url)
        (self.payload / "manifest.json").write_text("{")
        self.failure("stage", "payload-invalid", "stage", "example", self.url)
        broken = self.work / "not-a-directory"
        broken.write_text("leave this file alone")
        self.root = broken
        self.failure("stage", "filesystem", "stage", "example", self.url)
        self.assertEqual(broken.read_text(), "leave this file alone")

    def test_selection_conflict_and_unknown_action(self):
        folder = self.root / "example"
        folder.mkdir(parents=True)
        (folder / ".versions.json").write_text('{"active": 123}')
        self.failure("read", "selection-conflict", "read", "example")
        self.failure("invented", "internal", "dispatch", "example")

    def test_version_mismatch_does_not_publish(self):
        staged = self.root / "example/.stage"
        staged.mkdir(parents=True)
        (staged / "manifest.json").write_text(json.dumps({"id": "example", "version": "1.2.3"}))
        self.failure("activate", "version-mismatch", "activate", "example", "1.2.4", "")
        self.assertFalse((staged.parent / ".versions.json").exists())
        self.assertTrue(staged.is_dir())

    def test_failed_data_cleanup_remains_retryable(self):
        store = import_worker()
        folder = self.root / "example"
        (folder / "data").mkdir(parents=True)
        store.publish(folder, {"active": None, "previous": None, "cleanupPending": True})
        with patch.object(store.shutil, "rmtree", side_effect=PermissionError("cleanup sentinel")):
            outcome = store.worker_outcome(["remove", str(self.root), "example"])
        self.assertFalse(outcome["ok"])
        self.assertEqual((outcome["phase"], outcome["code"]), ("remove", "cleanup-pending"))
        self.assertTrue(store.selection(folder)["cleanupPending"])
        self.assertTrue((folder / "data").is_dir())
        self.assertTrue(self.worker("remove", "example")["ok"])
        self.assertFalse((folder / "data").exists())
        self.assertNotIn("cleanupPending", store.selection(folder))

    def test_acquisition_exception_classification(self):
        store = import_worker()
        failures = [(subprocess.TimeoutExpired(["git", "clone"], 45), "source-stalled"),
                    (subprocess.CalledProcessError(128, ["git"], stderr="git sentinel"), "source-unreachable"),
                    (FileNotFoundError("git missing"), "internal")]
        for error, code in failures:
            with self.subTest(code=code), patch.object(store.subprocess, "run", side_effect=error):
                outcome = store.worker_outcome(["catalog", str(self.root), "https://example.invalid/repo"])
            self.assertEqual((outcome["ok"], outcome["code"], outcome["phase"]), (False, code, "acquire"))
            self.assertIsInstance(outcome["detail"], str)


if __name__ == "__main__":
    unittest.main()
