#!/usr/bin/env python3
"""Guest-only: migrating an old plugin profile leaves no folder behind that nobody knows."""
from hashlib import sha256
import json

from qml_tree import TreeTest, main

IMPORTS = "import qs.Commons\nimport qs.Services.Plugins"
STARTUP = r'''
  SettingsBootstrap {}
  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      if (!Registry.initialProfileReady || !Settings.isLoaded || Registry._registryWriting || Registry._registryWritePending)
        return;
      running = false;
      const corners = Settings.data.general.hotCorners;
      check("commands", [corners.topLeft, corners.topRight, corners.bottomLeft, corners.bottomRight], JSON.parse(Quickshell.env("CORNERS")));
      finish();
    }
  }
'''


class LeftoversTest(TreeTest):
    def profile(self, version, states):
        """A shell tree with a profile of that version."""
        tree = self.tree()
        tree.product_shell()
        tree.product("builtin")
        tree.shell(IMPORTS, STARTUP)
        self.config = tree.root / "config/atmosphera"
        self.plugins = self.config / "plugins"
        self.plugins.mkdir(parents=True)
        source = {"name": "Built-in", "url": f"file://{tree.root}/builtin/plugins", "enabled": True}
        (self.config / "plugins.json").write_text(json.dumps({"version": version, "sources": [source], "states": states(tree)}))
        return tree

    def payload(self, name, settings=None):
        folder = self.plugins / name
        folder.mkdir()
        plugin = name.split(":")[-1]
        (folder / "Main.qml").write_text("import QtQuick\nItem { property var pluginApi: null }\n")
        (folder / "manifest.json").write_text(json.dumps({
            "id": plugin, "name": plugin, "version": "1.0.0", "author": "Atmosphera", "description": "fixture",
            "entryPoints": {"main": "Main.qml"}, "metadata": {"settingsSchema": {"version": 1, "fields": {}}}}))
        if settings is not None:
            (folder / "settings.json").write_text(json.dumps(settings))
        return folder

    def start(self, tree, corners=("", "", "", "")):
        self.assertShellPasses(tree, seconds=90, session=True, CORNERS=json.dumps(corners))
        return json.loads((self.config / "plugins.json").read_text())

    def test_units(self):
        self.assertUnitsPass("tst_plugin_profile_leftovers.qml")

    def test_a_retired_icon_set_is_known_until_its_folder_is_gone(self):
        key = None

        def states(tree):
            nonlocal key
            url = f"file://{tree.root}/Plugins"
            key = sha256(url.encode()).hexdigest()[:6] + ":noctalia-icons-legacy"
            return {key: {"enabled": True, "sourceUrl": url}}

        tree = self.profile(2, states)
        folder = self.payload(key)
        tree.program("rm", "exit 1")
        self.assertIn(key, self.start(tree)["states"])
        self.assertTrue(folder.exists())
        (tree.root / "bin/rm").unlink()
        after = self.start(tree)
        self.assertFalse(folder.exists())
        self.assertNotIn(key, after["states"])
        self.assertEqual(after["version"], 7)

    def hot_corners(self):
        tree = self.profile(5, lambda tree: {"mine": {"enabled": False, "sourceUrl": None}})
        corners = {"corners": {"TopLeft": "orphan command"}}
        self.payload("mine")
        self.leftovers = [self.payload("57e8d5:hot-corners", corners), self.payload(".flat-abc123:hot-corners", corners)]
        return tree

    def assertGone(self, after):
        found = sorted(path.name for path in self.plugins.iterdir() if "hot-corners" in path.name and path.is_dir())
        self.assertEqual(found, [])
        self.assertEqual([key for key in after["states"] if "hot-corners" in key], [])
        self.assertEqual(after["version"], 7)
        self.assertTrue((self.plugins / "mine").is_dir())

    def test_hot_corners_folders_without_an_entry_are_backed_up_and_removed(self):
        tree = self.hot_corners()
        self.assertGone(self.start(tree))
        backups = list((self.config / "backups").glob("plugins-v6-*"))
        self.assertEqual(len(backups), 1)
        for folder in self.leftovers:
            self.assertTrue((backups[0] / "plugins" / folder.name / "settings.json").is_file(), folder.name)
        self.assertGone(self.start(tree))
        self.assertEqual(list((self.config / "backups").glob("plugins-v6-*")), backups)

    def test_an_interrupted_removal_is_finished_by_the_next_start(self):
        for stop in ("*/settings/plugins/*", "*/plugins/*:hot-corners"):
            with self.subTest(stop=stop):
                tree = self.hot_corners()
                files = [self.config / f"settings/plugins/57e8d5:hot-corners{suffix}.json" for suffix in ("", ".config")]
                files[0].parent.mkdir(parents=True)
                for file in files:
                    file.write_text("{}")
                # Only the removal of the folders themselves ends in the bare key.
                tree.program("rm", f'for path do case "$path" in {stop}) exit 1 ;; esac; done\nexec /usr/bin/rm "$@"')
                self.assertEqual(self.start(tree)["version"], 5)
                (tree.root / "bin/rm").unlink()
                self.assertGone(self.start(tree))
                self.assertEqual([file for file in files if file.exists()], [])

    def test_older_settings_are_not_taken_over_after_an_interruption(self):
        key = "abc123:hot-corners"
        tree = self.profile(5, lambda tree: {key: {"enabled": True, "sourceUrl": None}})
        self.payload(key, {"corners": {"TopLeft": "old", "TopRight": "given up"}})
        saved = self.config / f"settings/plugins/{key}.json"
        saved.parent.mkdir(parents=True)
        saved.write_text(json.dumps({"corners": {"TopLeft": "new"}}))
        tree.program("rm", f'case "$*" in "-rf "*/plugins/{key}) exit 1 ;; esac\nexec /usr/bin/rm "$@"')
        self.assertEqual(self.start(tree, ("new", "", "", ""))["version"], 5)
        (tree.root / "bin/rm").unlink()
        self.assertEqual(self.start(tree, ("new", "", "", ""))["version"], 7)
        self.assertFalse((self.plugins / key).exists() or saved.exists())

    def moved_copy(self, settings):
        """An enabled install that only the copy of an interrupted move still has."""
        self.key = "abc123:hot-corners"
        tree = self.profile(5, lambda tree: {self.key: {"enabled": True, "sourceUrl": None}})
        self.copy = self.payload(".flat-" + self.key)
        (self.copy / "settings.json").write_text(settings)
        general = self.config / "settings/general.json"
        general.parent.mkdir(parents=True)
        general.write_text(json.dumps({"hotCorners": {"topRight": "mine"}}))
        return tree

    def test_commands_only_the_copy_has_are_taken_over(self):
        tree = self.moved_copy(json.dumps({"corners": {"TopLeft": "kept", "TopRight": "not mine"}}))
        after = self.start(tree, ("kept", "mine", "", ""))
        self.assertEqual((after["version"], after["states"].get(self.key), self.copy.exists()), (7, None, False))
        self.assertEqual(len(list(self.config.glob(f"backups/plugins-v6-*/plugins/{self.copy.name}/settings.json"))), 1)

    def test_a_copy_that_cannot_be_read_stays(self):
        tree = self.moved_copy(json.dumps({"corners": {"TopLeft": "kept"}}))
        (self.copy / "settings.json").chmod(0)
        self.assertEqual(self.start(tree, ("", "mine", "", ""))["version"], 5)
        (self.copy / "settings.json").chmod(0o600)
        self.assertEqual(self.start(tree, ("kept", "mine", "", ""))["version"], 7)

    def test_a_copy_nobody_understands_stays_installed_but_off(self):
        tree = self.moved_copy("{broken")
        after = self.start(tree, ("", "mine", "", ""))
        self.assertEqual(after["version"], 7)
        self.assertFalse(after["states"].get(self.key, {}).get("enabled", False))
        self.assertEqual((self.plugins / self.key / "settings.json").read_text(), "{broken")

    def test_folders_that_cannot_be_listed_are_looked_for_again(self):
        tree = self.hot_corners()
        tree.program("python3", 'case "$*" in *install-keys*) exit 3 ;; esac\nexec /usr/bin/python3 "$@"')
        self.assertEqual(self.start(tree)["version"], 5)
        self.assertTrue(self.leftovers[0].is_dir())
        (tree.root / "bin/python3").unlink()
        self.assertGone(self.start(tree))


if __name__ == "__main__":
    main()
