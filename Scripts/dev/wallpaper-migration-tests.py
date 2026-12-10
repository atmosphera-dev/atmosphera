#!/usr/bin/env python3
"""Unit cases for the 0.14 built-in wallpaper data migration."""

from pathlib import Path
import importlib.util
from hashlib import sha256
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

PYTHON = Path(__file__).resolve().parents[1] / "python"
sys.path.insert(0, str(PYTHON))
from src.wallpaper_migration import rewrite_builtin_wallpaper_paths

STORE_SPEC = importlib.util.spec_from_file_location("plugin_install_store", PYTHON / "plugin-install-store.py")
STORE = importlib.util.module_from_spec(STORE_SPEC)
STORE_SPEC.loader.exec_module(STORE)


class LegacyWallpaperPackAdmission(unittest.TestCase):
    def test_manifest_form_not_id_or_other_entry_points(self):
        with TemporaryDirectory() as scratch:
            payload = Path(scratch)
            (payload / "Directory.qml").mkdir()
            (payload / "Source.qml").write_text("import QtQuick\nItem {}\n")
            for entry, unsupported in ((".", True), ("pictures", True), ("Directory.qml", True),
                                       ("Source.qml", False), (None, False), (7, False)):
                with self.subTest(entry=entry):
                    manifest = {"id": "custom-local", "entryPoints": {"main": "Main.qml", "wallpapers": entry}}
                    self.assertEqual(STORE.is_legacy_wallpaper_pack(payload, manifest), unsupported)

    def test_cold_and_live_scan_only_read_unsupported_payloads(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            for key, versioned in (("flat-pack", False), ("versioned-pack", True)):
                folder = root / key
                payload = folder / "1.0.0" if versioned else folder
                payload.mkdir(parents=True)
                if versioned:
                    (folder / STORE.SELECTION).write_text('{"active":"1.0.0","previous":null}')
                (payload / "manifest.json").write_text(json.dumps({
                    "id": key, "version": "1.0.0", "name": "Legacy", "author": "Local",
                    "description": "fixture", "entryPoints": {"wallpapers": ".", "main": "Main.qml"},
                }))
                (payload / "landscape.png").write_bytes(b"picture")
                if not versioned:
                    (folder / "data").mkdir()
                    (folder / "data/keep").write_bytes(b"do not touch")

            def inventory():
                return {path.relative_to(root): (path.stat().st_ino, path.read_bytes() if path.is_file() else None)
                        for path in root.rglob("*")}

            before = inventory()
            for cold in (True, False):
                rows = STORE.scan(root, root / "bundled", [], cold)
                self.assertEqual(set(rows), {"flat-pack", "versioned-pack"})
                for key, row in rows.items():
                    self.assertEqual(row["manifest"]["id"], key)
                    self.assertEqual(row["unsupported"], "legacy-wallpaper-pack")
                self.assertEqual(inventory(), before)
            snapshot = json.dumps({"kind": "local", "path": str(root)})
            for action in ("ensure-data", "read", "remove", "stage"):
                with self.subTest(action=action), self.assertRaisesRegex(ValueError, "legacy-wallpaper-pack"):
                    STORE.main(action, root, "versioned-pack", *((snapshot,) if action == "stage" else ()))
                self.assertEqual(inventory(), before)
            outcome = STORE.main("stage-source", root, snapshot, "versioned-pack")["rows"][0]["outcome"]
            self.assertEqual((outcome["ok"], outcome["code"], outcome["detail"]),
                             (False, "payload-invalid", "legacy-wallpaper-pack"))
            self.assertEqual(inventory(), before)

    def test_preflight_reads_backup_only_and_unreadable_without_a_lock(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            for folder, key, entry in ((".flat-backup", "backup", "."), ("supported", "supported", "View.qml")):
                path = root / folder
                path.mkdir()
                (path / "manifest.json").write_text(json.dumps({
                    "id": key, "version": "1.0.0", "name": key, "description": "Fixture", "author": "Local",
                    "entryPoints": {"wallpapers": entry},
                }))
                if entry == "View.qml":
                    (path / entry).write_text("import QtQuick\nItem {}\n")
            (root / "broken").mkdir()
            (root / "broken/manifest.json").write_text("invalid JSON")
            with patch.object(STORE, "install_transaction", side_effect=AssertionError("preflight took a write lock")):
                self.assertEqual(STORE.main("protected-migration-keys", root), ["backup", "broken"])
            self.assertFalse((root / "backup").exists())
            self.assertEqual(STORE.main("bootstrap", root, str(root / "bundled"))["supported"]["manifest"]["version"], "1.0.0")
            STORE.main("ensure-data", root, "supported")
            self.assertTrue((root / "supported/data").is_dir())


class RewriteBuiltinWallpaperPaths(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.old = root / "bf8796:atmosphera-wallpapers"
        self.new = root / "bf8796:builtin-wallpapers" / "1.0.0"
        self.light = self.old / "1.0.0" / "one.jpg"
        self.dark = self.old / "two.png"
        self.light.parent.mkdir(parents=True)
        self.new.mkdir(parents=True)
        for path, content in ((self.light, b"one"), (self.dark, b"two")):
            path.write_bytes(content)
            (self.new / path.name).write_bytes(content)

    def test_all_saved_routes_and_the_locker_projection(self):
        light, dark = map(str, (self.light, self.dark))
        new_light, new_dark = map(str, (self.new / self.light.name, self.new / self.dark.name))
        neighbor = str(self.old) + "-local/one.jpg"
        workspace = {"light": dark, "dark": light, "name": "Work"}
        cache = {
            "wallpapers": {"DP-1": {"light": light, "dark": dark},
                           "unplugged": dark, "DP-2": {"light": neighbor, "dark": ""}},
            "workspaceWallpapers": {"niri:42": workspace},
            "activeWorkspaceWallpapers": {"DP-1": workspace},
            "defaultWallpaper": light,
            "other": neighbor,
        }
        rewritten = rewrite_builtin_wallpaper_paths(cache, [self.old], self.new)
        expected_workspace = {"light": new_dark, "dark": new_light, "name": "Work"}
        self.assertEqual(rewritten, {
            "wallpapers": {"DP-1": {"light": new_light, "dark": new_dark},
                           "unplugged": new_dark, "DP-2": {"light": neighbor, "dark": ""}},
            "workspaceWallpapers": {"niri:42": expected_workspace},
            "activeWorkspaceWallpapers": {"DP-1": expected_workspace},
            "defaultWallpaper": new_light,
            "other": neighbor,
        })
        self.assertEqual(cache["wallpapers"]["DP-1"]["light"], light)
        self.assertEqual(rewrite_builtin_wallpaper_paths(rewritten, [self.old], self.new), rewritten)

    def test_different_or_missing_bytes_refuse_the_rewrite(self):
        cache = {"wallpapers": {"DP-1": {"light": str(self.light), "dark": str(self.dark)}}}
        new_dark = self.new / self.dark.name
        new_dark.write_bytes(b"new")
        with self.assertRaisesRegex(ValueError, "two.png"):
            rewrite_builtin_wallpaper_paths(cache, [self.old], self.new)
        new_dark.unlink()
        with self.assertRaisesRegex(ValueError, "two.png"):
            rewrite_builtin_wallpaper_paths(cache, [self.old], self.new)
        self.assertEqual(cache["wallpapers"]["DP-1"]["light"], str(self.light))

    def test_references_in_settings_chooser_and_colors(self):
        old_picture = str(self.light)
        new_picture = self.new / self.light.name
        folder = str(self.light.parent)
        cache = {
            "wallpaper": {"favorites": [{"path": old_picture, "appearance": "dark", "paletteColors": ["#123456"]}]},
            "chooser": {"recent": [folder, "/pictures"], "recentTimes": {folder: 411},
                        "appFolders": {"viewer": str(self.old)}, "sharedFolder": folder},
            "theme": {"wallpaper": self.light.as_uri(), "relative": "~/" + str(self.light.relative_to(self.old.parent))},
        }
        self.assertEqual(rewrite_builtin_wallpaper_paths(cache, [self.old], self.new, home=self.old.parent), {
            "wallpaper": {"favorites": [{"path": str(new_picture), "appearance": "dark", "paletteColors": ["#123456"]}]},
            "chooser": {"recent": [str(self.new), "/pictures"], "recentTimes": {str(self.new): 411},
                        "appFolders": {"viewer": str(self.new)}, "sharedFolder": str(self.new)},
            "theme": {"wallpaper": new_picture.as_uri(), "relative": "~/" + str(new_picture.relative_to(self.old.parent))},
        })

    def test_path_key_collision_does_not_drop_data(self):
        old_key = str(self.light.parent)
        new_key = str(self.new)
        with self.assertRaisesRegex(ValueError, "collide"):
            rewrite_builtin_wallpaper_paths({old_key: 411, new_key: 858}, [self.old], self.new)


class BuiltinWallpaperCutover(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name) / "plugins"
        self.old = self.root / "ddeeff:atmosphera-wallpapers"
        self.old_image = self.old / "1.0.0" / "picture.png"
        self.old_image.parent.mkdir(parents=True)
        self.old_image.write_bytes(b"preserved image bytes")
        legacy_manifest = self.old_image.with_name("manifest.json")
        legacy_manifest.write_text(json.dumps({
            "id": "atmosphera-wallpapers", "version": "1.0.0", "name": "Atmosphera Wallpapers",
            "author": "Atmosphera", "description": "Fixture", "entryPoints": {"wallpapers": "."},
        }))
        self.legacy_selection = self.old / STORE.SELECTION
        self.legacy_selection.write_text('{"active":"1.0.0","previous":null,"bundled":"1.0.0","activationId":1}')
        hashes = {path.name: sha256(path.read_bytes()).hexdigest() for path in (self.old_image, legacy_manifest)}
        self.published = patch.object(STORE, "LEGACY_WALLPAPER_HASHES", hashes, create=True)
        self.published.start()
        self.addCleanup(self.published.stop)
        self.new_key = "ddeeff:builtin-wallpapers"
        self.new = self.root / self.new_key
        self.new_image = self.new / "1.0.0" / self.old_image.name
        self.shipped = self.root.parent / "shipped" / "builtin-wallpapers"
        self.shipped.mkdir(parents=True)
        (self.shipped / "manifest.json").write_text(json.dumps({
            "id": "builtin-wallpapers", "name": "Built-in", "version": "1.0.0",
            "author": "Atmosphera", "description": "Fixture", "entryPoints": {"wallpapers": "WallpaperView.qml"},
        }))
        (self.shipped / "WallpaperView.qml").write_text("import QtQuick\nItem {}\n")
        (self.shipped / self.old_image.name).write_bytes(self.old_image.read_bytes())
        self.cache = self.root.parent / "wallpapers.json"
        self.cache.write_text(json.dumps({"wallpapers": {"DP-1": str(self.old_image)}}))

    def migrate(self, migration_input=None):
        return STORE.main("migrate-wallpapers", str(self.root), self.new_key,
                          str(self.shipped.parent), str(self.cache), self.old.name,
                          migration_input=migration_input)

    def test_seed_local_disk_before_cutover_and_retry(self):
        shipped = self.shipped.parent / "local-disk"
        shipped.mkdir()
        manifest = json.loads((self.shipped / "manifest.json").read_text())
        manifest.update(id="local-disk", name="Local Disk")
        (shipped / "manifest.json").write_text(json.dumps(manifest))
        (shipped / "WallpaperView.qml").write_text("import QtQuick\nItem {}\n")
        copied = self.root / "ddeeff:local-disk"
        with patch.object(STORE, "publish_wallpaper_cache", side_effect=OSError("interrupted cache write")):
            with self.assertRaisesRegex(OSError, "interrupted cache write"):
                self.migrate({"seedLocalDisk": True})
        selected = copied / STORE.SELECTION
        before = selected.stat().st_ino, selected.read_bytes()
        self.assertEqual(json.loads(before[1])["bundled"], "1.0.0")
        self.assertTrue(self.migrate({"seedLocalDisk": True})["localDiskSeeded"])
        self.assertEqual((selected.stat().st_ino, selected.read_bytes()), before)

    def test_seed_local_disk_does_not_adopt_an_unowned_flat_install(self):
        orphan = self.root / "ddeeff:local-disk"
        orphan.mkdir()
        manifest = orphan / "manifest.json"
        manifest.write_bytes(b"user-managed file with unrecognized format")
        before = manifest.stat().st_ino, manifest.read_bytes()
        self.assertFalse(self.migrate({"seedLocalDisk": True})["localDiskSeeded"])
        self.assertEqual(list(orphan.iterdir()), [manifest])
        self.assertEqual((manifest.stat().st_ino, manifest.read_bytes()), before)

    def test_existing_old_form_destination_is_not_written(self):
        self.new.mkdir()
        file = self.new / "manifest.json"
        manifest = json.loads((self.shipped / "manifest.json").read_text())
        manifest["entryPoints"]["wallpapers"] = "."
        file.write_text(json.dumps(manifest))
        cache, original = self.cache.read_bytes(), file.read_bytes()
        with patch.object(STORE, "install_transaction", side_effect=AssertionError("migration took a write lock")):
            with self.assertRaisesRegex(ValueError, "legacy-wallpaper-pack"):
                self.migrate()
        self.assertEqual(list(self.new.iterdir()), [file])
        self.assertEqual(file.read_bytes(), original)
        self.assertEqual(self.cache.read_bytes(), cache)

    def test_cache_commit_failure_preserves_old_path_and_retries(self):
        before = self.cache.read_bytes()
        with patch.object(STORE, "publish_wallpaper_cache", side_effect=OSError("interrupted cache write")) as publish:
            with self.assertRaisesRegex(OSError, "interrupted cache write"):
                self.migrate()
            self.assertEqual(publish.call_args.args, (self.cache, {"wallpapers": {"DP-1": str(self.new_image)}}))
        self.assertEqual(self.cache.read_bytes(), before)
        self.assertTrue(self.old_image.is_file())
        # The retry uses the already selected and validated payload.
        selection = (self.new / STORE.SELECTION).read_bytes()
        self.assertEqual(json.loads(selection)["active"], "1.0.0")
        self.migrate()
        self.assertEqual((self.new / STORE.SELECTION).read_bytes(), selection)
        self.assertEqual(json.loads(self.cache.read_bytes())["wallpapers"]["DP-1"], str(self.new_image))
        self.assertEqual(self.old_image.read_bytes(), self.new_image.read_bytes())

    def test_retired_registry_entry_is_excluded_but_old_payload_is_untouched(self):
        before = {file.relative_to(self.old): (file.stat().st_ino, file.read_bytes())
                  for file in self.old.rglob("*") if file.is_file()}
        self.assertEqual(self.migrate(), {"retired": [self.old.name], "preserved": [], "settings": []})
        published = self.cache.read_bytes()
        for action in ("bootstrap", "scan"):
            rows = STORE.main(action, str(self.root), str(self.shipped.parent), "--retired=" + self.old.name)
            self.assertNotIn(self.old.name, rows)
            self.assertIn(self.new_key, rows)
            self.migrate()
            self.assertEqual({file.relative_to(self.old): (file.stat().st_ino, file.read_bytes())
                              for file in self.old.rglob("*") if file.is_file()}, before)
            self.assertEqual(self.cache.read_bytes(), published)

    def test_mismatched_payload_keeps_old_selection_usable(self):
        (self.shipped / self.old_image.name).write_bytes(b"different image")
        before = self.cache.read_bytes()
        with self.assertRaisesRegex(ValueError, "Cannot preserve built-in wallpaper"):
            self.migrate()
        self.assertEqual(self.cache.read_bytes(), before)
        self.assertTrue(self.old_image.is_file())

    def test_cache_files_publish_and_settings_edits_return_to_owner(self):
        favorite = {"path": str(self.old_image), "appearance": "dark", "paletteColors": ["#123456"]}
        favorites = ["wallpaper", "favorites"]
        other = ["general", "avatarImage"]
        settings = self.root.parent / "settings.json"
        settings.write_text(json.dumps({"wallpaper": {"favorites": [favorite]}}))
        original = settings.read_bytes()
        history = self.cache.with_name("filechooser.json")
        old_dir = str(self.old_image.parent)
        new_dir = str(self.new_image.parent)
        history.write_text(json.dumps({"recent": [old_dir], "recentTimes": {old_dir: 400}}))
        result = self.migrate({"settings": [[favorites, [favorite]], [other, "/unrelated/image.jpg"]]})
        self.assertEqual(result["settings"], [[favorites, [dict(favorite, path=str(self.new_image))]]])
        self.assertEqual(settings.read_bytes(), original)
        self.assertEqual(json.loads(history.read_bytes()), {"recent": [new_dir], "recentTimes": {new_dir: 400}})
        self.assertEqual(json.loads(self.cache.read_bytes())["wallpapers"]["DP-1"], str(self.new_image))
        self.assertTrue(self.old_image.is_file())

    def test_no_cache_still_replaces_the_old_payload(self):
        self.cache.unlink()
        self.migrate()
        self.assertFalse(self.cache.exists())
        self.assertEqual(self.old_image.read_bytes(), b"preserved image bytes")
        self.assertEqual(self.new_image.read_bytes(), self.old_image.read_bytes())

    def test_chooser_history_merges_the_two_spellings_of_the_old_folder(self):
        history = self.cache.with_name("filechooser.json")
        old, version, new = map(str, (self.old, self.old_image.parent, self.new_image.parent))
        history.write_text(json.dumps({
            "sharedFolder": version, "appFolders": {"other": "/elsewhere"},
            "recent": [old, "/elsewhere", version, "/third"],
            "recentTimes": {old: 400, version: 900, "/elsewhere": 200},
            "unrelated": {"keep": [True, 3]},
        }))
        self.assertEqual(self.migrate()["retired"], [self.old.name])
        self.assertEqual(json.loads(history.read_bytes()), {
            "sharedFolder": new, "appFolders": {"other": "/elsewhere"},
            "recent": [new, "/elsewhere", "/third"],
            "recentTimes": {new: 900, "/elsewhere": 200},
            "unrelated": {"keep": [True, 3]},
        })

    def test_modified_copy_is_neither_rewritten_nor_retired(self):
        original_cache = self.cache.read_bytes()
        original_image = self.old_image.read_bytes()
        extra = self.old_image.with_name("personal.png")
        extra.write_bytes(b"user image")
        receipt = self.migrate()
        self.assertEqual(receipt["preserved"], [self.old.name])
        self.assertEqual(receipt["retired"], [])
        self.assertEqual(self.cache.read_bytes(), original_cache)
        self.assertEqual(self.old_image.read_bytes(), original_image)
        self.assertEqual(extra.read_bytes(), b"user image")
        self.assertEqual(self.new_image.read_bytes(), original_image)

    def test_unverified_local_key_is_not_touched_during_cutover_or_scan(self):
        local = self.root / "123abc:atmosphera-wallpapers"
        STORE.shutil.copytree(self.old, local)
        local_image = local / "1.0.0" / self.old_image.name
        untouched_version = local / "0.9.0"
        untouched_version.mkdir()
        self.cache.write_text(json.dumps({"wallpapers": {"DP-1": str(self.old_image), "DP-2": str(local_image)}}))
        self.assertEqual(self.migrate(), {"retired": [self.old.name], "preserved": [], "settings": []})
        STORE.main("bootstrap", str(self.root), str(self.shipped.parent), "--preserve=" + local.name)
        self.assertEqual(json.loads(self.cache.read_bytes())["wallpapers"], {"DP-1": str(self.new_image), "DP-2": str(local_image)})
        self.assertEqual(local_image.read_bytes(), b"preserved image bytes")
        self.assertTrue(untouched_version.is_dir())
        self.assertFalse(self.root.joinpath(".lock-" + local.name).exists())

    def test_cold_scan_preserves_old_files_when_migration_is_pending(self):
        # Cold scan ordinarily collects versions not held by a selection.
        # The failed migration may still need one of those paths on retry.
        self.legacy_selection.unlink()
        args = ("bootstrap", str(self.root), str(self.shipped.parent))
        STORE.main(*args, "--preserve=" + self.old.name)
        self.assertTrue(self.old_image.is_file())
        STORE.main(*args)
        self.assertFalse(self.old_image.exists())


if __name__ == "__main__":
    unittest.main()
