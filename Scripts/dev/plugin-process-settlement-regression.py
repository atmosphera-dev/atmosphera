#!/usr/bin/env python3
"""Guest-only: plugin startup goes on when one of its programs can't start."""
from hashlib import sha256
import json
import os
from pathlib import Path

from qml_tree import TreeTest, main

UNITS = r'''
  property var expected: [
    ["output", {ran: true, code: 0, success: true, stdout: "out", stderr: ""}],
    ["no collector", {ran: true, code: 0, success: true, stdout: "", stderr: ""}],
    ["failure", {ran: true, code: 4, success: false, stdout: "part", stderr: ""}],
    ["missing", {ran: false, code: -1, success: false, stdout: "", stderr: ""}],
    ["crash", {ran: false, code: -1, success: false, stdout: "", stderr: ""}],
    ["throws", {ran: false, code: -1, success: false, stdout: "", stderr: ""}],
    ["nothing", {ran: false, code: -1, success: false, stdout: "", stderr: ""}]
  ]
  property var results: ({})
  Component { id: plain; Process {} }
  Component { id: collecting; Process { stdout: StdioCollector {} } }
  function builder(name) {
    if (name === "throws")
      return () => { throw new Error("can't be made"); };
    if (name === "nothing")
      return () => null;
    const commands = {
      "output": ["printf", "out"],
      "no collector": ["true"],
      "failure": ["sh", "-c", "printf part; exit 4"],
      "missing": ["no-such-program-here"],
      "crash": ["sh", "-c", "kill -9 $$"]
    };
    return () => (name === "no collector" ? plain : collecting).createObject(root, {command: commands[name]});
  }
  function settled(name, result) {
    results[name] = (results[name] ?? []).concat({ran: OwnedProcess.ranToEnd(result), code: OwnedProcess.exitCode(result), success: result.success, stdout: result.stdout, stderr: result.stderr});
    if (Object.keys(results).length < expected.length)
      return;
    for (const [name, outcome] of expected)
      check(name, results[name], [outcome]);
    finish();
  }
  Component.onCompleted: {
    for (const [name] of expected)
      OwnedProcess.runBuilt(builder(name), result => settled(name, result));
  }
'''

# Reports what plugin startup ended with, however it ended.
STARTUP = r'''
  SettingsBootstrap {}
  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      if (!Registry.initialProfileReady || !Settings.isLoaded)
        return;
      running = false;
      console.log("REPORT STARTUP " + JSON.stringify({states: Registry.pluginStates, sources: Registry.pluginSources.length, loaded: Registry._loadedVersion, v5: Registry._v5Pending}));
      finish();
    }
  }
'''

STATE = r'''
  SettingsBootstrap {}
  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      if (!Registry.initialProfileReady)
        return;
      running = false;
      Service.loadPluginState("noted", state => {
        console.log("REPORT STATE " + JSON.stringify(state));
        Service.loadManifest(Quickshell.env("TREE") + "/manifest.json", (ok, manifest) => {
          console.log("REPORT MANIFEST " + JSON.stringify([ok, manifest]));
          finish();
        });
      });
    }
  }
'''

# A plugin that keeps notes in its shared state, as the shell loads it.
PLUGIN = r'''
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
      console.log("REPORT LOADED " + JSON.stringify([!!Service.getPluginAPI("noted"), Service.getPluginError("noted")?.entryPoint ?? ""]));
      finish();
    }
  }
'''
SKIPPED = "demo-custom-lockscreen"
IMPORTS = "import QtQuick.Window\nimport qs.Commons\nimport qs.Services.Plugins"


def programs_without(tree, *missing):
    """A PATH with every program of this guest but the missing ones."""
    folder = tree.root / "programs"
    folder.mkdir()
    for directory in os.environ["PATH"].split(":"):
        for program in Path(directory).iterdir() if Path(directory).is_dir() else ():
            if program.name not in missing and not (folder / program.name).is_symlink():
                (folder / program.name).symlink_to(program)
    return str(folder)


def report(log, name):
    marker = f"REPORT {name} "
    lines = [line.split(marker, 1)[1] for line in log.splitlines() if marker in line]
    assert len(lines) == 1, log
    return json.loads(lines[0])


class SettlementTest(TreeTest):
    def test_outcomes(self):
        tree = self.tree()
        tree.product("Helpers")
        tree.shell('import "Helpers/OwnedProcess.js" as OwnedProcess', UNITS)
        self.assertShellPasses(tree)

    def shell(self, body, profile=None):
        tree = self.tree()
        tree.product_shell()
        tree.product("builtin")
        tree.shell(IMPORTS, body)
        self.config = tree.root / "config/atmosphera"
        self.config.mkdir()
        if profile is not None:
            (self.config / "plugins.json").write_text(json.dumps(profile))
        return tree

    def start(self, tree, *missing):
        return self.assertShellPasses(tree, seconds=60, session=True, PATH=f"{tree.root / 'bin'}:{programs_without(tree, *missing)}")

    def seeded(self):
        file = self.config / "plugins.json"
        return json.loads(file.read_text())["states"] if file.exists() else None

    def bundled(self):
        return {manifest.parent.name for manifest in (self.source / "builtin/plugins").glob("*/manifest.json")}

    def test_first_start_with_every_program(self):
        started = report(self.start(self.shell(STARTUP)), "STARTUP")
        self.assertEqual({key.split(":")[1] for key in started["states"]}, self.bundled())
        self.assertEqual(self.seeded().keys(), started["states"].keys())

    def assertOneSkipped(self, tree, message):
        log = self.start(tree)
        started = report(log, "STARTUP")
        self.assertEqual({key.split(":")[1] for key in started["states"]}, self.bundled() - {SKIPPED})
        self.assertEqual(self.seeded().keys(), started["states"].keys())
        self.assertEqual(sum(message in line for line in log.splitlines()), 1, log)

    def test_an_unreadable_manifest_costs_only_its_plugin(self):
        tree = self.shell(STARTUP)
        manifest = tree.root / "builtin/plugins" / SKIPPED / "manifest.json"
        manifest.chmod(0)
        self.assertFalse(os.access(manifest, os.R_OK), "run this as a normal user")
        self.assertOneSkipped(tree, f"its manifest can't be read: {manifest}")

    def test_a_list_with_an_error_is_used(self):
        tree = self.shell(STARTUP)
        tree.program("find", f"""case "$1" in
*/builtin/plugins) /usr/bin/find "$@" | grep -v /{SKIPPED}/; exit 1 ;;
esac
exec /usr/bin/find "$@\"""")
        self.assertOneSkipped(tree, "may be incomplete: exit code 1")

    def test_first_start_when_a_step_cannot_start(self):
        for program in ("sh", "cat"):
            with self.subTest(missing=program):
                tree = self.shell(STARTUP)
                started = report(self.start(tree, program), "STARTUP")
                # An incomplete list must not become the profile: the next start sets it up.
                self.assertIsNone(self.seeded())
                self.assertEqual(started["states"], {})
                (tree.root / "programs").rename(tree.root / "programs-before")
                again = report(self.start(tree), "STARTUP")
                self.assertEqual({key.split(":")[1] for key in again["states"]}, self.bundled())

    def test_an_existing_profile_is_used_when_the_check_for_it_cannot_start(self):
        states = {"mine": {"enabled": True, "sourceUrl": None}}
        profile = {"version": 7, "sources": [{"name": "Mine", "url": "file:///mine", "enabled": True}], "states": states}
        started = report(self.start(self.shell(STARTUP, profile), "sh"), "STARTUP")
        self.assertEqual((started["states"], started["sources"]), (states, 1))
        self.assertEqual(self.seeded(), states)

    def test_an_old_profile_is_not_migrated_from_a_list_that_cannot_be_read(self):
        tree = self.shell(STARTUP)
        url = f"file://{tree.root}/builtin/plugins"
        key = sha256(url.encode()).hexdigest()[:6] + ":atmosphera-icons"
        profile = {"version": 4, "sources": [{"name": "Built-in", "url": url, "enabled": True}],
                   "states": {key: {"enabled": True, "sourceUrl": url}}}
        (self.config / "plugins.json").write_text(json.dumps(profile))
        started = report(self.start(tree, "sh"), "STARTUP")
        self.assertEqual((started["loaded"], started["v5"]), (4, True))
        self.assertTrue(started["states"][key]["enabled"])
        self.assertTrue(self.seeded()[key]["enabled"])
        self.assertEqual(json.loads((self.config / "plugins.json").read_text())["version"], 4)
        self.assertFalse((self.config / "backups").exists())

    def test_plugin_state_that_cannot_be_read_is_not_empty(self):
        for text, missing, state, kept in (('{"notes": 3}', (), {"notes": 3}, True), (None, (), {}, False),
                                           ("{broken", (), {}, False), ('{"notes": 3}', ("cat",), None, True),
                                           ("{broken", ("mv",), None, True)):
            with self.subTest(text=text, missing=missing):
                tree = self.shell(STATE, {"version": 7, "sources": [], "states": {}})
                (tree.root / "manifest.json").write_text('{"id": "noted"}')
                file = tree.root / "state/atmosphera/plugins/noted/state.json"
                file.parent.mkdir(parents=True)
                if text is not None:
                    file.write_text(text)
                log = self.start(tree, *missing)
                self.assertEqual(report(log, "STATE"), state)
                self.assertEqual(report(log, "MANIFEST"), [False, None] if "cat" in missing else [True, {"id": "noted"}])
                self.assertEqual(file.exists(), kept)
                if kept:
                    self.assertEqual(file.read_text(), text)

    def test_a_plugin_without_its_state_ends_its_load(self):
        for missing, expected in (((), [True, ""]), (("cat",), [False, "state"])):
            with self.subTest(missing=missing):
                tree = self.shell(PLUGIN, {"version": 7, "sources": [], "states": {"noted": {"enabled": True}}})
                version = self.config / "plugins/noted/1.0.0"
                version.mkdir(parents=True)
                (version.parent / ".versions.json").write_text('{"active": "1.0.0", "previous": null}')
                (version / "Main.qml").write_text("import QtQuick\nItem { required property var pluginApi }\n")
                (version / "manifest.json").write_text(json.dumps({
                    "id": "noted", "name": "Noted", "version": "1.0.0", "author": "Atmosphera", "description": "fixture",
                    "entryPoints": {"main": "Main.qml"}, "metadata": {"settingsSchema": {"version": 1, "fields": {}}}}))
                self.assertEqual(report(self.start(tree, *missing), "LOADED"), expected)


if __name__ == "__main__":
    main()
