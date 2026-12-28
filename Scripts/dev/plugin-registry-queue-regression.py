#!/usr/bin/env python3
"""Guest-only: a failed write of plugins.json never holds up the registry's later saves and reloads, and the
key map of the v5 migration always ends as the last uninstall left it."""
import json
import os
import unittest

from qml_tree import TreeTest, main

SHELL = r'''
  readonly property int refusals: Number(Quickshell.env("REFUSALS"))
  property int refused: 0
  property string step: "start"
  SettingsBootstrap {}
  // Changes who may write the folder, or keeps a copy of the file, and then goes on.
  Process {
    id: outside
    onExited: root.advance()
  }
  function run(next, command) {
    step = next;
    outside.command = command;
    outside.running = true;
  }
  function advance() {
    const folder = Settings.configDir;
    if (step === "refuse") {
      step = "refused";
      Registry.addPluginSource("One", "file:///one");
    } else if (step === "allow") {
      step = "retried";
      Registry.save();
    } else if (step === "keep") {
      step = "reload";
      Registry.addPluginSource("Two", "file:///two");
      Registry.reloadFromDisk(result => {
        check("reload", [result.status, Registry.pluginSources.map(source => source.name)], ["reloaded", ["One", "Two"]]);
        finish();
      });
    }
  }
  // Each save has ended, one way or the other, before the next step.
  function settled() {
    const folder = Settings.configDir;
    if (step === "start") {
      run("refuse", ["chmod", "500", folder]);
    } else if (step === "refused" && ++refused < refusals) {
      Registry.save();
    } else if (step === "refused") {
      run("allow", ["chmod", "700", folder]);
    } else if (step === "retried") {
      run("keep", ["cp", Registry.pluginsFile, Quickshell.env("TREE") + "/after-retry.json"]);
    }
  }
  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      if (Registry.initialProfileReady && Settings.isLoaded && !outside.running && !Registry._registryWriting && !Registry._registryWritePending)
        root.settled();
    }
  }
'''


KEYS_FILE = "plugins-v5-keys.json"
# The first write of the key map is late or fails; "$TREE/first" tells that it is over.
FIRST_WRITE = f'''case "$*" in
  *{KEYS_FILE}*)
    if mkdir "$TREE/started" 2>/dev/null; then
      code=1
      [ "$FAULT" = fail ] || {{ sleep 1; /bin/sh "$@"; code=$?; }}
      touch "$TREE/first"
      exit $code
    fi ;;
esac
exec /bin/sh "$@"'''

UNINSTALLS = r'''
  readonly property var keys: JSON.parse(Quickshell.env("KEYS"))
  property bool asked: false
  SettingsBootstrap {}
  function wait(process, condition) {
    process.command = ["bash", "-c", "until " + condition + "; do sleep .05; done"];
    process.running = true;
  }
  Process {
    id: first
    onExited: {
      if (Quickshell.env("FAULT") === "fail")
        Registry.save();
      root.wait(last, "[ \"$(cat \"$KEYS_FILE\" 2>/dev/null)\" = \"$EXPECTED\" ]");
    }
  }
  Process {
    id: last
    onExited: root.finish()
  }
  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      if (!Registry.initialProfileReady || !Settings.isLoaded || Registry._registryWriting || root.asked)
        return;
      root.asked = true;
      Registry._v5KeyMap = Object.assign({}, root.keys);
      for (const id of ["a", "b"])
        Registry.publishInstall("aaaaaa:" + id, {});
      root.wait(first, "[ -e \"$TREE/first\" ]");
    }
  }
'''


class RegistryQueueTest(TreeTest):
    def test_the_key_map_ends_as_the_last_uninstall_left_it(self):
        for fault, ids, expected in (("late", "abc", {"builtin:c": "aaaaaa:c"}), ("late", "ab", None),
                                     ("fail", "abc", {"builtin:c": "aaaaaa:c"})):
            with self.subTest(fault=fault, ids=ids):
                tree = self.tree()
                tree.product_shell()
                tree.product("builtin")
                tree.program("sh", FIRST_WRITE)
                tree.shell("import qs.Commons\nimport qs.Services.Plugins", UNINSTALLS)
                states = {"aaaaaa:" + name: {"enabled": False, "sourceUrl": "file:///x/builtin/plugins"} for name in ids}
                tree.write("config/atmosphera/plugins.json", json.dumps({"version": 7, "sources": [], "states": states}))
                file = tree.root / "config/atmosphera" / KEYS_FILE
                # The shell ends once the first write is over and the file is as expected.
                self.assertShellPasses(tree, seconds=30, session=True, FAULT=fault, KEYS_FILE=str(file),
                                       KEYS=json.dumps({"builtin:" + name: "aaaaaa:" + name for name in ids}),
                                       EXPECTED=json.dumps(expected, separators=(",", ":")) if expected else "")
                self.assertEqual(json.loads(file.read_text()) if file.exists() else None, expected)

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_the_same_state_is_written_once_the_file_can_be(self):
        for refusals in (1, 2):
            with self.subTest(refusals=refusals):
                tree = self.tree()
                tree.product_shell()
                tree.product("builtin")
                tree.shell("import qs.Commons\nimport qs.Services.Plugins", SHELL)
                config = tree.root / "config/atmosphera"
                config.mkdir()
                (config / "plugins.json").write_text(json.dumps({"version": 7, "sources": [], "states": {}}))
                try:
                    log = self.assertShellPasses(tree, seconds=60, session=True, REFUSALS=str(refusals))
                finally:
                    config.chmod(0o700)
                self.assertEqual(log.count("saving plugins.json failed"), refusals, log)
                names = [[source["name"] for source in json.loads(file.read_text())["sources"]]
                         for file in (tree.root / "after-retry.json", config / "plugins.json")]
                self.assertEqual(names, [["One"], ["One", "Two"]])


if __name__ == "__main__":
    main()
