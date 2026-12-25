#!/usr/bin/env python3
"""Guest-only: generated input-method binds are retried until written and loaded, one run at a time."""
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
    check("earlier facts are not changed", both, {"/a": "1", "/b": "2"});
    finish();
  }
'''

# Watches the disk; each step starts when the condition before it holds.
SHELL = r'''
  property string reloads: ""
  property string binds: ""
  readonly property string scenario: Quickshell.env("SCENARIO")
  function warned(text) { return Receipt.warnings.some(line => line.includes(text)); }
  function ends() { return reloads.split("\n").filter(line => line.startsWith("end")).length; }
  function run(script) { Quickshell.execDetached(["sh", "-c", "cd \"$TREE\"; " + script]); }
  property var steps: ({
    write: [
      [() => warned("write failed"), () => run("rm -r \"config/hypr/$BLOCKED\"")],
      [() => ends() > 0, () => check("the binds are loaded", binds.includes("SUPER, A,"), true)]
    ],
    reload: [
      [() => warned("reload failed"), () => {
        check("the binds are written", binds.includes("SUPER, A,"), true);
        run("stat -c %i config/hypr/atmosphera-input.conf > inode; rm refuse");
      }],
      [() => Receipt.notes.some(line => line.includes("reloaded Hyprland")), () => {}]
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
    command: ["sh", "-c", "cd \"$TREE\"; cat reloads 2>/dev/null; echo =; cat config/hypr/atmosphera-input.conf 2>/dev/null"]
    stdout: StdioCollector { id: seen }
    onExited: {
      const parts = seen.text.split("=\n");
      root.reloads = parts[0];
      root.binds = parts[1];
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
  *effective-binds.py*) printf '{"owners":{},"entries":[],"unknown":"","writable":true,"directory":"%s","route":%s,"fcitx5":true}\n' "$TREE/config/hypr" "$ROUTE" ;;
  *watch-binds.py*) exec cat > /dev/null ;;
esac'''
# Reports which binds it found when it started and when it ended.
HYPRCTL = r'''found() { cksum < "$TREE/config/hypr/atmosphera-input.conf"; }
echo "start $(found)" >> "$TREE/reloads"
while [ -e "$TREE/hold" ]; do sleep .05; done
echo "end $(found)" >> "$TREE/reloads"
[ ! -e "$TREE/refuse" ]'''


class InputBindsPublicationTest(TreeTest):
    def service(self):
        tree = self.tree()
        tree.product("Services/Keyboard/InputMethodBinds.qml", "Helpers")
        tree.singleton("Commons/Receipt.qml", "property var warnings: []\nproperty var notes: []")
        tree.singleton("Commons/Logger.qml", "function d() {}\nfunction i(...words) { Receipt.notes = Receipt.notes.concat([words.join(' ')]); }\n"
                       "function w(...words) { Receipt.warnings = Receipt.warnings.concat([words.join(' ')]); }")
        tree.singleton("Commons/Settings.qml", '''
          readonly property string configDir: Quickshell.env("TREE") + "/config/atmosphera/"
          property var data: ({inputMethod: {switches: [], nextKeys: ["Super+A"], legacyI18nChecked: true}, bindings: {environment: "none"}})''')
        tree.singleton("Services/Compositor/CompositorService.qml",
                       "property bool isNiri: false\nproperty bool isHyprland: true\nproperty bool isMango: false")
        tree.singleton("Services/Keyboard/InputMethodService.qml",
                       "property bool fcitx5Available: true\nproperty var availableIMs: []\nfunction validateCombo() { return ''; }")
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
