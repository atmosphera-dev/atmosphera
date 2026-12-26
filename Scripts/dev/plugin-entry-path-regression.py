#!/usr/bin/env python3
"""Guest-only: a manifest entry point is the same file to the store, the checks and the shell."""
from importlib.util import module_from_spec, spec_from_file_location
import json
import shutil
import subprocess
import sys

from qml_tree import TreeTest, main

KEY = "abc123:odd"
# Without double quotes: Qt can crash on exit after it loaded a QML file named like 'My "main".qml'.
MAIN = "My 100%20 main's.qml"
ICONS = "\"icons\" 100%25.json"
MARK = "mark #1? 100%25.svg"
FIXTURE = "Scripts/dev/fixtures/plugin-entry-paths.js"

RULES = r'''
  property url made
  Component.onCompleted: {
    for (const [entry, path, suffix] of Examples.EXAMPLES)
      check("entry " + JSON.stringify(entry), EntryPath.parse(entry), path === undefined ? null : {path: path, suffix: suffix});
    check("a missing entry", EntryPath.parse(undefined), null);
    for (const name of ["a.svg", "svg/a..b.svg", "mark #1? 100%25.svg", "mdi:home.svg", "/a.svg", "%2e%2e/a.svg"])
      check("a literal name inside " + JSON.stringify(name), EntryPath.staysInside(name), true);
    for (const name of ["", " ", "..", "../a.svg", "svg/../../a.svg", "svg/..", ".\n./a.svg", "a.svg\n", "a\u0000.svg", undefined, null, 7, ["a.svg"]])
      check("not a literal name inside " + JSON.stringify(name), EntryPath.staysInside(name), false);

    check("a plain path stays as it is", EntryPath.fileUrl("/a/abc123:pack/1.0.0/Main.qml"), "file:///a/abc123:pack/1.0.0/Main.qml");
    check("URL characters in a name", EntryPath.fileUrl("/a%20/b?c#d.qml"), "file:///a%2520/b%3Fc%23d.qml");
    check("an entry with a query", EntryPath.url("/a #1", "Main.qml?v=2"), "file:///a %231/Main.qml?v=2");
    check("the file of an entry with a query", EntryPath.filePath("/a #1", "Main.qml?v=2"), "/a #1/Main.qml");
    check("a refused entry keeps its name", [EntryPath.filePath("/a", "../b?c"), EntryPath.url("/a", "../b?c")], ["/a/../b?c", "file:///a/../b%3Fc"]);
    check("a broken escape", EntryPath.pathForUrl("file:///a/100%.qml"), "/a/100%.qml");

    // What Qt makes of the URL is the file itself, for every accepted name.
    for (const [entry, path] of Examples.EXAMPLES) {
      if (path === undefined || path === ".")
        continue;
      made = EntryPath.url("/50% of #1?", entry);
      check("back from the URL of " + JSON.stringify(entry), EntryPath.pathForUrl(made).replace("/./", "/"), ("/50% of #1?/" + path).replace("/./", "/"));
    }
    finish();
  }
'''

CHAIN = r'''
  readonly property string key: "abc123:odd"
  readonly property string copy: Quickshell.env("TREE") + "/copy 100%25 #1?"
  readonly property string installed: Settings.configDir + "plugins/" + key + "/1.0.0"
  property bool switched: false
  property bool done: false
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
    function onPluginLoadError(id, entryPoint, message) {
      if (id !== root.key || root.done)
        return;
      root.done = true;
      check("no load error", [entryPoint, message], []);
      finish();
    }
  }
  Image { id: mark }
  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: root.look()
  }
  function look() {
    if (done)
      return;
    const dir = switched ? copy : installed;
    const instance = Service.getPluginAPI(key)?.mainInstance;
    if (!Service.canPresentPlugin(key) || !instance || instance.pluginApi.pluginDir !== dir)
      return;
    const icon = IconRegistry.resolve("mark");
    if (!icon || Registry.pluginPathForUrl(icon.source).indexOf(dir) !== 0)
      return;
    mark.source = icon.source;
    if (mark.status !== Image.Ready && mark.status !== Image.Error)
      return;
    const what = switched ? "working copy" : "installed";
    check(what + ": main", [instance.word, instance.sibling], ["loaded", dir + "/part.js"]);
    check(what + ": icon", [mark.status, Registry.pluginPathForUrl(icon.source)], [Image.Ready, dir + "/" + Quickshell.env("MARK")]);
    if (switched) {
      done = true;
      finish();
      return;
    }
    switched = true;
    mark.source = "";
    check("the copy is accepted", Service.setPluginWorkingCopy(key, copy), true);
  }
'''


def examples(source):
    text = (source / FIXTURE).read_text(encoding="utf-8")
    return json.loads(text.split("const EXAMPLES =", 1)[1].strip().removesuffix(";"))


class EntryPathTest(TreeTest):
    def module(self, name, path):
        sys.path[:0] = [str(self.source / "Scripts/python"), str(self.source / "Scripts/dev")]
        spec = spec_from_file_location(name, self.source / path)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def store(self, *arguments):
        result = subprocess.run([sys.executable, "-B", self.source / "Scripts/python/plugin-install-store.py", *arguments],
                                capture_output=True, text=True, timeout=30)
        return json.loads(result.stdout)

    def payload(self, folder, entries, files=("Main.qml",)):
        folder.mkdir(parents=True)
        for name in files:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text("import QtQuick\nItem {}\n")
        (folder / "manifest.json").write_text(json.dumps({
            "id": folder.name, "name": "Odd", "version": "1.0.0", "author": "Atmosphera", "description": "fixture",
            "entryPoints": entries, "metadata": {"settingsSchema": {"version": 1, "fields": {}}}}))
        return folder

    def test_store_reads_every_example(self):
        module = self.module("plugin_entry_path", "Scripts/python/plugin_entry_path.py")
        for entry, *expected in examples(self.source):
            with self.subTest(entry=entry):
                relative = module.relative_path(entry)
                self.assertEqual(relative and str(relative), expected[0].removeprefix("./") if expected else None)

    def test_shell_reads_every_example(self):
        tree = self.tree()
        tree.product("Helpers/PluginEntryPath.js", FIXTURE)
        tree.shell('import "Helpers/PluginEntryPath.js" as EntryPath\nimport "%s" as Examples' % FIXTURE, RULES)
        self.assertShellPasses(tree)

    def test_an_entry_stays_inside_the_plugin(self):
        module = self.module("plugin_entry_path", "Scripts/python/plugin_entry_path.py")
        tree = self.tree()
        folder = self.payload(tree.root / "plugin", {}, ("Main.qml", "parts/Main.qml"))
        (folder / "inside.qml").symlink_to("parts/Main.qml")
        (tree.root / "outside.qml").write_text("")
        (folder / "outside.qml").symlink_to(tree.root / "outside.qml")
        for entry, found in (("Main.qml?v=1", True), ("parts/Main.qml", True), ("inside.qml", True), ("outside.qml", False),
                             ("parts", False), (".", False), ("missing.qml", False), ("../outside.qml", False)):
            with self.subTest(entry=entry):
                self.assertEqual(module.entry_file(folder, entry) is not None, found)

    def test_store_and_checks_accept_the_same_entries(self):
        lint = self.module("plugin_entry_points", "Scripts/dev/plugin_entry_points.py")
        tree = self.tree()
        for number, (entry, *expected) in enumerate(examples(self.source)):
            if expected and expected[0] == ".":
                continue
            with self.subTest(entry=entry):
                catalog = tree.root / f"catalog-{number}"
                folder = self.payload(catalog / "odd", {"main": entry}, expected[:1])
                plugins = tree.root / f"plugins-{number}"
                staged = self.store("stage", plugins, KEY, json.dumps({"kind": "local", "path": str(catalog)}))
                self.assertEqual(staged["ok"], bool(expected), staged["detail"])
                self.assertEqual(lint.entry_file(folder, entry) is not None, bool(expected))

    def test_wallpaper_views_with_a_query_are_not_old_picture_folders(self):
        tree = self.tree()
        for name, entry, code in (("view", "View.qml?v=2", "ok"), ("folder", "pictures", "payload-invalid"),
                                  ("odd-folder", "pictures?v=2", "payload-invalid")):
            with self.subTest(entry=entry):
                self.payload(tree.root / name / "odd", {"wallpapers": entry}, ("View.qml", "pictures/a.png"))
                staged = self.store("stage", tree.root / "plugins", KEY,
                                    json.dumps({"kind": "local", "path": str(tree.root / name)}))
                self.assertEqual(staged["code"], code, staged["detail"])

    def test_one_payload_runs_installed_and_as_a_working_copy(self):
        tree = self.tree()
        tree.product_shell()
        payload = self.payload(tree.root / "catalog/odd", {"main": MAIN + "?v=2", "icons": ICONS + "?v=2"}, ())
        (payload / MAIN).write_text('import QtQuick\nimport "part.js" as Part\nItem {\n  required property var pluginApi\n'
                                    '  readonly property string word: Part.word\n'
                                    '  readonly property string sibling: decodeURIComponent(Qt.resolvedUrl("part.js").toString().replace("file://", ""))\n}\n')
        (payload / "part.js").write_text('.pragma library\nconst word = "loaded";\n')
        (payload / ICONS).write_text(json.dumps({"icons": {"mark": {"filename": MARK}}}))
        (payload / MARK).write_text('<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"/>')
        shutil.copytree(payload, tree.root / "copy 100%25 #1?")
        config = tree.root / "config/atmosphera"
        snapshot = json.dumps({"kind": "local", "path": str(tree.root / "catalog")})
        for step in (("stage", config / "plugins", KEY, snapshot), ("activate", config / "plugins", KEY, "1.0.0", "")):
            outcome = self.store(*step)
            self.assertTrue(outcome["ok"], outcome["detail"])
        (config / "plugins.json").write_text(json.dumps({"version": 7, "sources": [], "states": {KEY: {"enabled": True}}}))
        tree.shell("import QtQuick.Window\nimport qs.Commons\nimport qs.Services.Plugins\nimport qs.Services.UI", CHAIN)
        self.assertShellPasses(tree, seconds=90, session=True, MARK=MARK)


if __name__ == "__main__":
    main()
