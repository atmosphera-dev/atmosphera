#!/usr/bin/env python3
"""Guest-only: a plugin that was uninstalled stays uninstalled after a restart."""
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

PYTHON = Path(__file__).resolve().parents[1] / "python"
sys.path.insert(0, str(PYTHON))
SPEC = spec_from_file_location("plugin_install_store", PYTHON / "plugin-install-store.py")
STORE = module_from_spec(SPEC)
SPEC.loader.exec_module(STORE)
KEY = "abc123:pack"


def payload(folder, version="1.0.0", settings=None):
    folder.mkdir(parents=True)
    (folder / "Main.qml").write_text("import QtQuick\nItem {}\n")
    (folder / "manifest.json").write_text(json.dumps({
        "id": "pack", "name": "Pack", "version": version, "author": "Atmosphera",
        "description": "fixture", "entryPoints": {"main": "Main.qml"}}))
    if settings is not None:
        (folder / "settings.json").write_text(settings)
    return folder


class RemovedPlugin(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "plugins"
        self.root.mkdir()
        self.folder = self.root / KEY
        self.backup = self.root / (".flat-" + KEY)

    def start(self):
        """What a shell start lists as installed."""
        rows = STORE.main("bootstrap", self.root, str(self.root.parent / "bundled"))
        return {key: row["manifest"]["version"] for key, row in rows.items() if row["manifest"]}

    def install(self):
        payload(self.folder)
        self.assertEqual(self.start(), {KEY: "1.0.0"})
        (self.folder / "data").mkdir()
        (self.folder / "data/notes").write_text("mine")

    def remove(self):
        return STORE.main("remove", self.root, KEY)

    def test_a_leftover_backup_goes_with_the_plugin(self):
        self.install()
        payload(self.backup)
        self.assertEqual(self.remove(), {"manifest": None, "previous": None, "cleanupPending": False})
        self.assertFalse(self.backup.exists())
        self.assertFalse((self.folder / "data").exists())
        self.assertEqual(self.start(), {})

    def test_a_backup_of_an_earlier_uninstall_is_not_installed_or_deleted(self):
        self.install()
        self.remove()
        payload(self.backup)
        for _ in range(2):
            self.assertEqual(self.start(), {})
        self.assertTrue((self.backup / "Main.qml").is_file())

    def test_an_uninstall_that_stopped_halfway_is_finished_by_a_retry(self):
        self.install()
        payload(self.backup)
        with mock.patch.object(STORE.shutil, "rmtree", side_effect=OSError("busy")):
            with self.assertRaises(STORE.StoreFailure) as failure:
                self.remove()
        self.assertEqual(failure.exception.code, "cleanup-pending")
        self.assertTrue(self.backup.is_dir())
        self.assertEqual(self.start(), {})
        self.assertFalse(self.remove()["cleanupPending"])
        self.assertFalse(self.backup.exists())
        self.assertFalse((self.folder / "data").exists())

    def test_settings_outlive_the_backup(self):
        for own, expected in ((None, "backup"), ("own", "own")):
            with self.subTest(own=own):
                self.install()
                payload(self.backup, settings="backup")
                if own is not None:
                    (self.folder / "settings.json").write_text(own)
                self.remove()
                self.assertFalse(self.backup.exists())
                self.assertEqual((self.folder / "settings.json").read_text(), expected)
                STORE.shutil.rmtree(self.folder)

    def test_a_linked_backup_loses_only_the_link(self):
        self.install()
        elsewhere = payload(self.root.parent / "elsewhere", settings="kept")
        self.backup.symlink_to(elsewhere)
        self.remove()
        self.assertFalse(self.backup.is_symlink())
        self.assertEqual((elsewhere / "settings.json").read_text(), "kept")

    def test_other_plugins_keep_their_backups(self):
        self.install()
        other = payload(self.root / ".flat-other")
        self.remove()
        self.assertTrue((other / "manifest.json").is_file())

    def test_an_interrupted_move_is_still_finished(self):
        payload(self.backup, settings="old")
        self.folder.mkdir()
        self.assertEqual(self.start(), {KEY: "1.0.0"})
        self.assertFalse(self.backup.exists())
        self.assertEqual((self.folder / "settings.json").read_text(), "old")

    def test_a_plugin_copied_in_again_by_hand_is_installed(self):
        self.install()
        self.remove()
        for file in payload(self.root.parent / "copy", "2.0.0").iterdir():
            file.rename(self.folder / file.name)
        self.assertEqual(self.start(), {KEY: "2.0.0"})
        self.assertFalse(self.backup.exists())

    def test_reinstalling_finishes_the_uninstall_first(self):
        self.install()
        payload(self.backup)
        with mock.patch.object(STORE.shutil, "rmtree", side_effect=OSError("busy")):
            with self.assertRaises(STORE.StoreFailure):
                self.remove()
        catalog = payload(self.root.parent / "catalog/pack", "3.0.0").parent
        STORE.main("stage", self.root, KEY, json.dumps({"kind": "local", "path": str(catalog)}))
        STORE.main("activate", self.root, KEY, "3.0.0", "")
        self.assertFalse(self.backup.exists())
        self.assertFalse((self.folder / "data").exists())
        self.assertEqual(self.start(), {KEY: "3.0.0"})


if __name__ == "__main__":
    unittest.main()
