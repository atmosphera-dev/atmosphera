#!/usr/bin/env python3
"""Guest-only: plugins get their settings when the cache folder's name has URL characters."""
import json

from qml_tree import TreeTest, main

LOADED = r'''
  SettingsBootstrap {}
  Window {
    id: surface
    width: 100
    height: 100
    visible: true
    Component.onCompleted: Service.pluginContainer = surface.contentItem
  }
  Connections {
    target: Service
    function onAllPluginsLoaded() {
      check("settings", [Service.getPluginAPI("noted")?.pluginSettings?.word ?? null, Service.getPluginError("noted")?.entryPoint ?? ""], ["hello", ""]);
      finish();
    }
  }
'''


class CachePathTest(TreeTest):
    def test_settings_in_any_cache_folder(self):
        for name in ("cache", "cache 100%25 #1?"):
            with self.subTest(cache=name):
                tree = self.tree()
                tree.product_shell()
                tree.shell("import QtQuick.Window\nimport qs.Commons\nimport qs.Services.Plugins", LOADED)
                config = tree.root / "config/atmosphera"
                version = config / "plugins/noted/1.0.0"
                version.mkdir(parents=True)
                (config / "plugins.json").write_text(json.dumps({"version": 7, "sources": [], "states": {"noted": {"enabled": True}}}))
                (version.parent / ".versions.json").write_text('{"active": "1.0.0", "previous": null}')
                (version / "Main.qml").write_text("import QtQuick\nItem { required property var pluginApi }\n")
                (version / "manifest.json").write_text(json.dumps({
                    "id": "noted", "name": "Noted", "version": "1.0.0", "author": "Atmosphera", "description": "fixture",
                    "entryPoints": {"main": "Main.qml"}, "metadata": {
                        "settingsSchema": {"version": 1, "fields": {"word": {"type": "String"}}},
                        "defaultSettings": {"word": "hello"}}}))
                cache = tree.root / name
                cache.mkdir(exist_ok=True)
                self.assertShellPasses(tree, seconds=60, session=True, XDG_CACHE_HOME=str(cache))
                self.assertTrue(list((cache / "atmosphera/plugin-schemas").glob("*/Store.qml")), "the cache was somewhere else")


if __name__ == "__main__":
    main()
