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
sys.path.insert(0, str(WORKER.parent))
import plugin_source_snapshot as Source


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
        self.catalog = self.work / "fixture catalog"
        self.payload = self.catalog / "example"
        self.payload.mkdir(parents=True)
        self.url = "file://" + str(self.catalog)
        self.snapshot = json.dumps({"kind": "local", "path": str(self.catalog)})

    def worker(self, action, *args, env=None, stdin=None):
        child = subprocess.run([sys.executable, "-B", str(WORKER), action, str(self.root), *args],
                               env=env, input=stdin, capture_output=True, text=True, timeout=20, check=False)
        self.assertEqual(child.stderr, "")
        self.assertEqual(len(child.stdout.splitlines()), 1)
        receipt = json.loads(child.stdout)
        self.assertEqual(receipt["v"], 1)
        self.assertEqual(receipt["ok"], child.returncode == 0)
        self.assertIsInstance(receipt["detail"], str)
        return receipt

    def failure(self, action, code, phase, *args, env=None, stdin=None):
        receipt = self.worker(action, *args, env=env, stdin=stdin)
        self.assertIs(receipt["ok"], False)
        self.assertEqual((receipt["code"], receipt["phase"]), (code, phase))
        self.assertNotIn("value", receipt)
        return receipt["detail"]

    def test_diagnostic_reads_typed_detail_and_falls_back_to_raw_streams(self):
        from plugin_core_probe import store_diagnostic

        stdout = '{"v":1,"ok":false,"code":"payload-invalid","phase":"stage","detail":"bad manifest"}\n'
        result = subprocess.CompletedProcess([], 1, stdout, "")
        self.assertEqual(store_diagnostic(result), "stage: payload-invalid: bad manifest")
        for stdout in ("truncated {", "[]", ""):
            result = subprocess.CompletedProcess([], 1, stdout, "child died\n")
            self.assertIn("child died", store_diagnostic(result))
            self.assertIn(stdout, store_diagnostic(result))

    def test_wallpaper_migration_cli_keeps_typed_stdin_and_outcomes(self):
        builtin = WORKER.parents[2] / "builtin/plugins"
        args = ("aa123b:builtin-wallpapers", str(builtin), str(self.work / "wallpapers.json"))
        protected = self.worker("protected-migration-keys")
        self.assertEqual(protected["value"], [])
        for raw in ("{", "[]", '{"settings":NaN}'):
            self.failure("migrate-wallpapers", "payload-invalid", "migrate-wallpapers", *args, stdin=raw)
        self.assertFalse(self.root.exists())
        receipt = self.worker("migrate-wallpapers", *args, stdin='{"seedLocalDisk":true}')
        self.assertEqual(receipt["value"], {"retired": [], "preserved": [], "settings": [], "localDiskSeeded": True})
        self.assertTrue((self.root / "aa123b:builtin-wallpapers/.versions.json").is_file())
        self.assertTrue((self.root / "aa123b:local-disk/.versions.json").is_file())

    def test_install_keys_are_the_folders_and_the_backups_of_a_move(self):
        self.assertEqual(self.worker("install-keys")["value"], [])
        for name in ("aa123b:one", "two", ".flat-aa123b:three", ".flat-two", ".stage", "not a key"):
            (self.root / name).mkdir(parents=True)
        (self.root / "file").write_text("")
        self.assertEqual(self.worker("install-keys")["value"], ["aa123b:one", "aa123b:three", "two"])

    def test_store_decoder_preserves_finite_numbers(self):
        parse = import_worker().decode_store_json
        for literal, expected in (("0.0", 0.0), ("-1.25", -1.25), ("2.5e4", 25000.0)):
            self.assertEqual(parse(literal), expected)
        for literal in ("NaN", "Infinity", "-Infinity", "1e999", "-1e999"):
            with self.subTest(literal=literal), self.assertRaisesRegex(ValueError, "non-finite"):
                parse(literal)

    def test_decode_source_request_distinguishes_snapshots_and_source_urls(self):
        decode = import_worker().decode_source_request
        self.assertEqual(decode(self.snapshot), json.loads(self.snapshot))
        self.assertEqual(decode(json.dumps(self.url), allow_url=True), self.url)
        for raw in (json.dumps(self.url), "{", '{"kind":"local","path":NaN}'):
            with self.subTest(raw=raw), self.assertRaises(Source.StoreFailure) as caught:
                decode(raw)
            self.assertEqual((caught.exception.code, caught.exception.phase), ("source-rejected", "acquire"))

    def test_catalog_invalid_is_distinct_from_invalid_source(self):
        self.failure("resolve", "source-rejected", "acquire", "ext::not-a-transport")
        self.failure("catalog", "source-rejected", "acquire", "{")
        self.failure("catalog", "catalog-invalid", "catalog", self.snapshot)
        registry = self.catalog / "registry.json"
        for raw in ["{", '{"plugins": {}}', '{"plugins": [null]}',
                    '{"plugins": [{"id": "bad/id", "version": "1.0.0"}]}',
                    '{"plugins": [{"id": "example", "version": "1"}, {"id": "example", "version": "1"}]}']:
            with self.subTest(raw=raw):
                registry.write_text(raw)
                self.failure("catalog", "catalog-invalid", "catalog", self.snapshot)
        registry.write_text('{"plugins": []}')
        receipt = self.worker("catalog", self.snapshot)
        self.assertIs(receipt["ok"], True)
        self.assertEqual(receipt["value"], {"plugins": []})

    def test_catalog_rejects_non_finite_numbers_before_serializing(self):
        registry = self.catalog / "registry.json"
        template = '{"plugins":[{"id":"example","version":"1.0.0","metadata":{"number":NUMBER}}]}'
        for action, source in (("catalog", self.snapshot), ("catalog-source", self.url)):
            for literal in ("NaN", "Infinity", "-Infinity", "1e999", "-1e999"):
                with self.subTest(action=action, literal=literal):
                    registry.write_text(template.replace("NUMBER", literal))
                    self.failure(action, "catalog-invalid", action, source)
            registry.write_text(template.replace("NUMBER", "2.5e4"))
            value = self.worker(action, source)["value"]
            catalog = value if action == "catalog" else value["catalog"]
            self.assertEqual(catalog["plugins"][0]["metadata"]["number"], 25000.0)

    def test_failed_git_diagnostic_stays_in_detail(self):
        tools = self.work / "bin"
        tools.mkdir()
        git = tools / "git"
        git.write_text("#!/bin/sh\nprintf '%s\\n' 'git-diagnostic-sentinel' >&2\nexit 128\n")
        git.chmod(0o700)
        detail = self.failure("resolve", "source-unreachable", "acquire", "https://example.invalid/plugins",
                              env=dict(os.environ, PATH=str(tools)))
        self.assertIn("git-diagnostic-sentinel", detail)

    def test_bad_payload_and_filesystem_do_not_share_a_code(self):
        self.failure("stage", "payload-invalid", "stage", "example", self.snapshot)
        (self.payload / "manifest.json").write_text("{")
        self.failure("stage", "payload-invalid", "stage", "example", self.snapshot)
        broken = self.work / "not-a-directory"
        broken.write_text("leave this file alone")
        self.root = broken
        self.failure("stage", "filesystem", "stage", "example", self.snapshot)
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
        failures = [("Operation too slow. Less than 1 bytes/sec transferred the last 30 seconds", "source-stalled"),
                    ("The requested URL returned error: 403", "source-rejected"),
                    ("git sentinel", "source-unreachable")]
        for detail, code in failures:
            with self.subTest(code=code):
                failure = Source.git_diagnostic(128, detail)
                self.assertEqual((failure.code, failure.phase, str(failure)), (code, "acquire", detail))
        store = import_worker()
        with patch.object(Source.subprocess, "Popen", side_effect=FileNotFoundError("git missing")):
            outcome = store.worker_outcome(["resolve", str(self.root), "https://example.invalid/repo"])
        self.assertEqual((outcome["ok"], outcome["code"], outcome["phase"], outcome["detail"]),
                         (False, "internal", "acquire", "git missing"))

    def test_reaper_setup_failure_is_typed_and_not_required_for_local_sources(self):
        import contextlib
        import io

        store = import_worker()
        (self.catalog / "registry.json").write_text('{"plugins": []}')
        with (patch.object(Source, "enable_reaping", side_effect=PermissionError("reaper unavailable")) as reaper,
              patch.object(store.signal, "signal"), patch.object(Source.subprocess, "Popen") as git):
            for action, arg, expected in (("catalog-source", self.url, (0, True, "ok", "catalog-source")),
                                           ("resolve", "https://example.invalid/repo", (1, False, "internal", "acquire"))):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    rc = store.cli([action, str(self.root), arg])
                receipt = json.loads(output.getvalue())
                self.assertEqual((rc, receipt["ok"], receipt["code"], receipt["phase"]), expected)
            reaper.assert_called_once_with()
            git.assert_not_called()


if __name__ == "__main__":
    unittest.main()
