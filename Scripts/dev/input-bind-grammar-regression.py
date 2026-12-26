#!/usr/bin/env python3
"""Guest-only: a generated input method bind says what was set, or isn't written.

The real settings, key check and generator run; the result is the file the compositor
reads. A real niri judges its own file when it is installed. --keysyms compares the
key names with the xkbcommon-keysyms.h of the guest.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from qml_tree import TreeTest, main

UNITS = r'''
  Component.onCompleted: {
    const all = (keys, grammar) => keys.map(key => Grammar.spelledKey(key, grammar));
    for (const grammar of ["niri", "hyprland", "mango"]) {
      const names = ["A", "1", "F13", "Space", "Henkan", "XF86AudioPlay", "xf86_audioplay", "bracketleft", "U263A", "0x100263a"];
      check("key names stay as they are, " + grammar, all(names, grammar), names);
      check("recorded names, " + grammar, all(["Esc", "Enter", "Del", "Ins", "PgUp", "PgDn", "[", ",", "\"", "`"], grammar),
            ["Escape", "KP_Enter", "Delete", "Insert", "Page_Up", "Page_Down", "bracketleft", "comma", "quotedbl", "grave"]);
      const bad = ["", "Foo", "NoSymbol", "A B", "A,exec", "A#", "Ж", "A\nB", "U7", "U110000", "0x0", "0x20000000", "constructor", "01"];
      check("no key names, " + grammar, all(bad, grammar), bad.map(() => ""));
    }
    const own = ["WheelScrollDown", "code:28", "mouse:272", "mouse_up", "switch:on:Lid", "28"];
    check("niri's own keys", all(own, "niri"), ["WheelScrollDown", "", "", "", "", ""]);
    check("Hyprland's own keys", all(own, "hyprland"), ["", "code:28", "mouse:272", "mouse_up", "switch:on:Lid", "code:28"]);
    check("mangowc's own keys", all(own, "mango"), ["", "code:28", "", "", "", ""]);
    check("any key without a grammar", all(["Foo"], ""), ["Foo"]);
    check("combos", ["Super+Alt+[", "Henkan", "Super+Foo"].map(combo => Grammar.spelledCombo(combo, "niri")), ["Super+Alt+bracketleft", "Henkan", ""]);
    const targets = ["mozc", "keyboard-us-altgr-intl", "a b", "a,b", "a#b", "$HOME", "a;b", "`a`", "'a'", "a*", "a\\b", "~a", "{{a}}"];
    check("targets of niri", targets.map(target => Grammar.carriesTarget(target, "niri")), targets.map(() => true));
    for (const grammar of ["hyprland", "mango"])
      check("targets of " + grammar, targets.map(target => Grammar.carriesTarget(target, grammar)), targets.map((target, i) => i < 2));
    check("a line break in a target", ["niri", "hyprland", "mango"].map(grammar => Grammar.carriesTarget("a\nb", grammar)), [false, false, false]);
    check("titles", Grammar.hyprlangTitle("C#, $x {{1}} \\"), "C##   x   1    ");
    check("node names", [Grammar.kdlNode("1"), Grammar.kdlNode("Super+1")], ["\"1\"", "Super+1"]);
    finish();
  }
'''

SHELL = r'''
  SettingsBootstrap { id: bootstrap }
  Timer {
    interval: 20
    repeat: true
    running: bootstrap.ready
    property bool asked: false
    onTriggered: {
      if (!Settings.isLoaded)
        return;
      if (!asked) {
        asked = true;
        const combos = JSON.parse(Quickshell.env("COMBOS"));
        console.log("REFUSED|" + JSON.stringify(combos.filter(combo => InputMethodService.validateCombo(combo) !== "")));
        InputMethodBinds.init();
      } else if (Object.keys(InputMethodBinds._written).length > 0 && !InputMethodBinds._writing) {
        stop();
        finish();
      }
    }
  }
'''

PYTHON = r'''case "$*" in
  *effective-binds.py*) printf '{"owners":{},"entries":[],"unknown":"","writable":true,"directory":"%s","route":true,"fcitx5":true}\n' "$TREE/config/wm" ;;
  *watch-binds.py*) exec cat > /dev/null ;;
  *) exec HOST_PYTHON "$@" ;;
esac'''

GOOD = ["Super+A", "Alt+Space", "Henkan", "Super+Esc", "Super+[", "Ctrl+PgUp", "1"]
BAD = ["Super+Foo", "Super+A B", "Super+Ж", "Super+A,exec"]


class BindGrammarTest(TreeTest):
    def written(self, compositor, switches, combos=()):
        """Return the files the running compositor would read, and the combos the settings page refuses."""
        tree = self.tree()
        tree.product_shell()
        flags = "\n".join(f"readonly property bool {name}: {str(name == compositor).lower()}" for name in ("isNiri", "isHyprland", "isMango"))
        tree.singleton("Services/Compositor/CompositorService.qml", flags)
        tree.program("python3", PYTHON.replace("HOST_PYTHON", sys.executable))
        tree.program("hyprctl", "")
        tree.program("mmsg", "")
        tree.write("config/atmosphera/settings/inputMethod.json",
                   json.dumps(dict(launchFcitx5=False, legacyI18nChecked=True, switches=switches)))
        tree.shell("import qs.Commons\nimport qs.Services.Keyboard", SHELL)
        status, log = tree.run(seconds=40, session=True, COMBOS=json.dumps(list(combos)))
        self.assertEqual(status, 0, log)
        refused = next(line.split("REFUSED|", 1)[1] for line in log.splitlines() if "REFUSED|" in line)
        return {path.name: path.read_text() for path in (tree.root / "config/wm").iterdir()}, json.loads(refused)

    def switch(self, *keys, target="mozc", label="Japanese"):
        return dict(keys=list(keys), target=target, mode="toggle", label=label)

    def test_rules(self):
        tree = self.tree()
        tree.product("Helpers/InputBindGrammar.js", "Helpers/KeysymNames.js")
        tree.shell('import "Helpers/InputBindGrammar.js" as Grammar', UNITS)
        self.assertShellPasses(tree)

    def test_only_keys_the_compositor_knows_are_written(self):
        switches = [self.switch(combo) for combo in GOOD + BAD]
        for compositor in ("isNiri", "isHyprland", "isMango"):
            with self.subTest(compositor=compositor):
                files, refused = self.written(compositor, switches, GOOD + BAD)
                self.assertEqual(refused, BAD)
                binds = {name: [line for line in text.splitlines() if "toggleIM" in line] for name, text in files.items()}
                self.assertEqual([len(lines) for lines in binds.values()], [len(GOOD)] * len(files), binds)
                lines = "\n".join(line for part in binds.values() for line in part)
                for name in ("Escape", "bracketleft", "Page_Up"):
                    self.assertIn(name, lines)
                if compositor == "isNiri" and shutil.which("niri"):
                    self.assertNiriAccepts(files["atmosphera-input.kdl"])

    def assertNiriAccepts(self, text):
        tree = self.tree()
        path = tree.write("config.kdl", text)
        result = subprocess.run(["niri", "validate", "--config", str(path)], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, text + result.stdout + result.stderr)

    def test_a_target_or_title_never_changes_the_line(self):
        switches = [self.switch("Super+A", target="a;touch"), self.switch("Super+B", target="$HOME"),
                    self.switch("Super+C", target="a#b"), self.switch("Super+D", label="C# input, $x")]
        for compositor in ("isHyprland", "isMango"):
            with self.subTest(compositor=compositor):
                files, _refused = self.written(compositor, switches)
                for name, text in files.items():
                    lines = [line for line in text.splitlines() if "toggleIM" in line]
                    self.assertEqual(len(lines), 1, text)
                    self.assertIn("atmosphera ipc inputmethod toggleIM mozc", lines[0])
                    if name.endswith(".conf"):
                        self.assertNotIn("#", lines[0].replace("##", ""))
                        self.assertNotIn("$", lines[0])

    def test_the_names_are_those_of_xkbcommon(self):
        if not self.keysyms:
            self.skipTest("no --keysyms")
        header = {name.lower() for name in re.findall(r"^#define XKB_KEY_(\w+)", self.keysyms.read_text(), re.M)} - {"nosymbol"}
        text = (self.source / "Helpers/KeysymNames.js").read_text()
        self.assertEqual(sorted(header - set(text[text.index("`") + 1:text.rindex("`")].split())), [])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--keysyms", type=Path)
    known, sys.argv[1:] = parser.parse_known_args()
    BindGrammarTest.keysyms = known.keysyms
    main()
