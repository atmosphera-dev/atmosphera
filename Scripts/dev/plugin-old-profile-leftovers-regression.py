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
      check("no imported commands", [corners.topLeft, corners.topRight, corners.bottomLeft, corners.bottomRight], ["", "", "", ""]);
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

    def start(self, tree):
        self.assertShellPasses(tree, seconds=90, session=True)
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

    def test_folders_that_cannot_be_listed_are_looked_for_again(self):
        tree = self.hot_corners()
        tree.program("python3", 'case "$*" in *install-keys*) exit 3 ;; esac\nexec /usr/bin/python3 "$@"')
        self.assertEqual(self.start(tree)["version"], 5)
        self.assertTrue(self.leftovers[0].is_dir())
        (tree.root / "bin/python3").unlink()
        self.assertGone(self.start(tree))


if __name__ == "__main__":
    main()
