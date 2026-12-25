#!/usr/bin/env python3
"""Guest-only: generated input-method binds are retried until written and loaded, one run at a time."""
import json

from qml_tree import TreeTest, main

UNITS = r'''
  Component.onCompleted: {
    const a = {path: "/a", content: "1"}, b = {path: "/b", content: "2"};
    const both = Receipts.confirm({}, [a, b]);
    check("nothing is known at first", Receipts.pending({}, [a, b]), [a, b]);
    check("confirmed files are current", Receipts.pending(both, [a, b]), []);
    check("only the changed file is due", Receipts.pending(both, [a, {path: "/b", content: "3"}]), [{path: "/b", content: "3"}]);
    const during = Receipts.forget(both, [{path: "/b", content: "3"}]);
    check("a failed write leaves its file unknown", [during, Receipts.pending(during, [a, b])], [{"/a": "1"}, [b]]);
    check("waits grow to their limit", [Receipts.retryWaits(250, 8000), Receipts.retryWaits(8000, 8000)], [{now: 250, next: 500}, {now: 8000, next: 8000}]);
    check("a shorter limit bounds the next wait", Receipts.retryWaits(60000, 8000), {now: 8000, next: 8000});
    check("earlier facts are not changed", both, {"/a": "1", "/b": "2"});
    finish();
  }
'''

# Watches the disk; each step starts when the condition before it holds.
SHELL = r'''
  property string reloads: ""
  property string binds: ""
  property string loaded: ""
  property string places: ""
  readonly property string scenario: Quickshell.env("SCENARIO")
  function warned(text) { return Receipt.warnings.some(line => line.includes(text)); }
  function ends() { return reloads.split("\n").filter(line => line.startsWith("end")).length; }
  function run(script) { Quickshell.execDetached(["sh", "-c", "cd \"$TREE\"; " + script]); }
  function refusals() { return reloads.split("\n").filter(line => line === "reload failed").length; }
  function idle() { return !InputMethodBinds._writing && !InputMethodBinds._reloadDue; }
  function request(mode, nextKeys) {
    Settings.data = Object.assign({}, Settings.data, {inputMethod: {legacyI18nChecked: true, nextKeys: nextKeys,
      switches: [{keys: ["Super+A"], target: "mozc", mode: mode, label: ""}]}});
  }
  property var steps: ({
    write: [
      [() => warned("write failed"), () => run("rm -r \"config/hypr/$BLOCKED\"")],
      [() => places.includes("blocked file") && idle(), () => check("the binds are loaded", [ends() > 0, binds.includes("SUPER, A,")], [true, true])]
    ],
    reload: [
      [() => warned("reload failed"), () => {
        check("the binds are written", binds.includes("SUPER, A,"), true);
        run("stat -c %i config/hypr/atmosphera-input.conf > inode; rm refuse");
      }],
      [() => Receipt.notes.some(line => line.includes("reloaded Hyprland")), () => {}]
    ],
    // The live binds and the file disagree while the compositor refuses to reload.
    refused: [
      [() => loaded.includes("toggleIM mozc") && idle(), () => run("touch refuse")],
      [() => places.includes("refuse"), () => request("set", [])],
      [() => refusals() >= 2, () => {
        check("the switch stays in the file", binds.includes("setIM mozc"), true);
        request("set", ["Super+B"]);
        InputMethodBinds.schedule();
        InputMethodBinds.regenerate();
      }],
      [() => refusals() >= 5, () => {
        check("a change waits for the reload", [binds.includes("setIM mozc"), binds.includes("SUPER, B,")], [true, false]);
        run("rm refuse");
      }],
      [() => loaded.includes("SUPER, B,") && idle(), () => {
        check("both changes are loaded", [loaded.includes("setIM mozc"), loaded.includes("toggleIM"), InputMethodBinds.conflictFor("Super+A")], [true, false, ""]);
      }]
    ],
    // Without live binds in the inventory, a compositor that never reloads can't hold up the file.
    files: [
      [() => binds.includes("toggleIM mozc"), () => {}],
      [() => refusals() >= 1, () => request("set", ["Super+B"])],
      [() => binds.includes("SUPER,B,"), () => {
        check("a later change reaches the file", [binds.includes("setIM mozc"), InputMethodBinds._reloadDue], [true, true]);
        run("rm refuse");
      }],
      [() => loaded.includes("SUPER,B,") && idle(), () => check("and is loaded in the end", loaded, binds)]
    ],
    held: [
      [() => reloads.includes("start"), () => {
        Settings.data = Object.assign({}, Settings.data, {inputMethod: {switches: [], nextKeys: ["Super+B"], legacyI18nChecked: true}});
      }],
      // The new keys wait for the reload, or were written underneath it.
      [() => InputMethodBinds._dirty || binds.includes("SUPER, B,"), () => run("rm hold")],
      [() => ends() === 2, () => check("the new keys are loaded", binds.includes("SUPER, B,"), true)]
    ]
  })[scenario]
  Component.onCompleted: InputMethodBinds.init()
  Process {
    id: look
    command: ["sh", "-c", "cd \"$TREE\"; cat reloads 2>/dev/null; echo =; cat \"config/${FOLDER:-hypr}/atmosphera-input.conf\" 2>/dev/null; echo =; cat loaded 2>/dev/null; echo =; [ ! -e refuse ] || echo refuse; [ ! -f \"config/hypr/$BLOCKED\" ] || echo blocked file"]
    stdout: StdioCollector { id: seen }
    onExited: {
      const parts = seen.text.split("=\n");
      root.reloads = parts[0];
      root.binds = parts[1];
      root.loaded = parts[2];
      root.places = parts[3];
      if (steps.length > 0 && steps[0][0]())
        steps.shift()[1]();
      if (steps.length > 0)
        return;
      timer.stop();
      finish();
    }
  }
  Timer {
    id: timer
    interval: 50
    repeat: true
    running: true
    onTriggered: if (!look.running) look.running = true
  }
'''

PYTHON = r'''case "$*" in
  *effective-binds.py*) [ -z "$LIVE" ] || exec /usr/bin/python3 "$@"
    printf '{"owners":{},"entries":[],"unknown":"","writable":true,"directory":"%s","route":%s,"fcitx5":true}\n' "$TREE/config/${FOLDER:-hypr}" "$ROUTE" ;;
  *watch-binds.py*) exec cat > /dev/null ;;
esac'''
# Reports which binds it found when it started and when it ended.
HYPRCTL = r'''[ -z "$LIVE" ] || exec /usr/bin/python3 "$TREE/live.py" "$@"
found() { cksum < "$TREE/config/hypr/atmosphera-input.conf"; }
echo "start $(found)" >> "$TREE/reloads"
while [ -e "$TREE/hold" ]; do sleep .05; done
echo "end $(found)" >> "$TREE/reloads"
[ ! -e "$TREE/refuse" ]'''

# A compositor as the real inventory sees it: its binds are those of the file it loaded last.
LIVE = r'''import json, os, sys
from pathlib import Path
tree = Path(os.environ["TREE"])
def log(line):
    with (tree / "reloads").open("a") as output:
        output.write(line + "\n")
if sys.argv[1:] in (["reload"], ["dispatch", "reload_config"]):
    if (tree / "refuse").exists():
        log("reload failed")
        sys.exit(1)
    folder = os.environ.get("FOLDER", "hypr")
    (tree / "loaded.new").write_bytes((tree / "config" / folder / "atmosphera-input.conf").read_bytes())
    (tree / "loaded.new").replace(tree / "loaded")
    log("reload ok")
else:
    log("binds")
    rows = []
    for line in (tree / "loaded").read_text().splitlines() if (tree / "loaded").exists() else []:
        if line.startswith("bindld = "):
            _mods, key, title, dispatcher, argument = (part.strip() for part in line[9:].split(",", 4))
            rows.append(dict(modmask=64, key=key, submap="", dispatcher=dispatcher, arg=argument, description=title))
    print(json.dumps(rows))
'''


class InputBindsPublicationTest(TreeTest):
    def service(self):
        tree = self.tree()
        tree.product("Services/Keyboard/InputMethodBinds.qml", "Helpers")
        tree.singleton("Commons/Receipt.qml", "property var warnings: []\nproperty var notes: []")
        tree.singleton("Commons/Logger.qml", "function d() {}\nfunction i(...words) { Receipt.notes = Receipt.notes.concat([words.join(' ')]); }\n"
                       "function w(...words) { Receipt.warnings = Receipt.warnings.concat([words.join(' ')]); }")
        tree.singleton("Commons/Settings.qml", '''
          readonly property string configDir: Quickshell.env("TREE") + "/config/atmosphera/"
          readonly property var switches: JSON.parse(Quickshell.env("SWITCHES") || "[]")
          property var data: ({inputMethod: {switches: switches, nextKeys: switches.length ? [] : ["Super+A"], legacyI18nChecked: true}, bindings: {environment: "none"}})''')
        tree.singleton("Services/Compositor/CompositorService.qml",
                       "property bool isNiri: false\nreadonly property bool isMango: Quickshell.env('FOLDER') === 'mango'\n"
                       "readonly property bool isHyprland: !isMango")
        tree.singleton("Services/Keyboard/InputMethodService.qml",
                       "property bool fcitx5Available: true\nproperty var availableIMs: []\nfunction validateCombo() { return ''; }\n"
                       "function validateSwitch() { return ''; }")
        tree.singleton("Services/UI/ToastService.qml", "function showNotice() {}")
        tree.program("python3", PYTHON)
        tree.program("hyprctl", HYPRCTL)
        tree.shell("import qs.Commons\nimport qs.Services.Keyboard", SHELL)
        (tree.root / "config/hypr").mkdir()
        return tree

    def reloads(self, tree):
        return (tree.root / "reloads").read_text().splitlines()

    def test_rules(self):
        tree = self.tree()
        tree.product("Helpers/InputBindReceipts.js")
        tree.shell('import "Helpers/InputBindReceipts.js" as Receipts', UNITS)
        self.assertShellPasses(tree)

    def test_a_failed_write_is_repeated(self):
        # A folder in the file's place: moving a file there would succeed, into the folder.
        for blocked, files in (("atmosphera-input.conf", ["atmosphera-input.conf"]),
                               ("atmosphera-input.lua", ["atmosphera-input.conf", "atmosphera-input.lua"])):
            with self.subTest(blocked=blocked):
                tree = self.service()
                folder = tree.root / "config/hypr"
                (folder / blocked).mkdir()
                self.assertShellPasses(tree, seconds=30, SCENARIO="write", BLOCKED=blocked,
                                       ROUTE="true" if len(files) == 2 else "false")
                self.assertEqual(sorted(path.name for path in folder.iterdir() if path.is_file()), files)

    def test_a_failed_reload_is_repeated_without_writing_again(self):
        tree = self.service()
        (tree.root / "refuse").touch()
        self.assertShellPasses(tree, seconds=30, SCENARIO="reload", ROUTE="false")
        self.assertEqual((tree.root / "config/hypr/atmosphera-input.conf").stat().st_ino,
                         int((tree.root / "inode").read_text()))

    def test_nothing_is_planned_while_a_reload_is_due(self):
        """A switch changes from toggle to set, the file is written, and the compositor refuses it for a while."""
        tree = self.service()
        tree.product("Scripts/python/src", "Scripts/bash/hypr-config-resolve.sh")
        tree.program("fcitx5", "")
        tree.write("live.py", LIVE)
        tree.write("config/hypr/hyprland.conf", "")
        switch = dict(keys=["Super+A"], target="mozc", mode="toggle", label="")
        self.assertShellPasses(tree, seconds=45, SCENARIO="refused", LIVE="1", SWITCHES=json.dumps([switch]))
        lines = self.reloads(tree)
        refused = lines[lines.index("reload failed"):]
        self.assertNotIn("binds", refused[:refused.index("reload ok")], "the live binds were read while a reload was due")

    def test_a_file_inventory_does_not_wait_for_a_reload(self):
        tree = self.service()
        tree.program("mmsg", 'exec /usr/bin/python3 "$TREE/live.py" "$@"')
        tree.write("live.py", LIVE)
        (tree.root / "config/mango").mkdir()
        (tree.root / "refuse").touch()
        switch = dict(keys=["Super+A"], target="mozc", mode="toggle", label="")
        self.assertShellPasses(tree, seconds=30, SCENARIO="files", FOLDER="mango", ROUTE="false", SWITCHES=json.dumps([switch]))
        lines = self.reloads(tree)
        self.assertEqual((lines[0], lines[-1]), ("reload failed", "reload ok"))

    def test_a_change_waits_for_the_running_reload(self):
        tree = self.service()
        (tree.root / "hold").touch()
        self.assertShellPasses(tree, seconds=30, SCENARIO="held", ROUTE="false")
        lines = self.reloads(tree)
        self.assertEqual([line.split()[0] for line in lines], ["start", "end", "start", "end"])
        self.assertEqual([line.split()[1:] for line in lines[::2]], [line.split()[1:] for line in lines[1::2]],
                         "the binds changed during a reload")


if __name__ == "__main__":
    main()
