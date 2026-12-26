#!/usr/bin/env python3
"""Guest-only: importing atmosphera-i18n.kdl never loses its shortcuts.

The real settings owner, the real import and the real niri session worker run on a
disposable profile. Only niri's IPC, fcitx5 and `rm` are stand-ins; `rm` can end the
shell right before or right after it removes the legacy file.
"""
import json
import os
import unittest

from qml_tree import ERRORS, TreeTest, main

FILE = "config/niri/atmosphera-i18n.kdl"
SECTION = "config/atmosphera/settings/inputMethod.json"
EDITED = '''binds {
    Super+Space hotkey-overlay-title="Input method: Russian" {
        spawn "atmosphera" "ipc" "inputmethod" "toggleIM" "keyboard-ru-mac";
    }
    Super+J hotkey-overlay-title="Input method: Japanese" {
        spawn "atmosphera" "ipc" "inputmethod" "setIM" "mozc";
    }
}
'''
SHIPPED_KEYS = [["Alt+Space"], ["Ctrl+Space"]]
EDITED_KEYS = [["Super+Space"], ["Super+J"]]

IPC = '''import QtQuick
Item {
  readonly property bool stateApiAvailable: true
  readonly property int peerPid: -1
  function activate(path, done) { Qt.callLater(done, true, ""); }
}
'''

# $PPID is the import's own `sh`, or the shell itself when that `sh` execs its last
# command. Only a process that really is Quickshell may be ended.
RM = '''case "$*" in
  *atmosphera-i18n.kdl)
    shell=$PPID
    until case "$(readlink "/proc/$shell/exe")" in */qs|*/quickshell|*/.quickshell-wrapped) ;; *) false ;; esac; do
      shell=$(ps -o ppid= -p "$shell" | tr -d ' ')
      [ "${shell:-1}" -gt 1 ] || { echo "no Quickshell above rm" >&2; exit 99; }
    done
    cp "$TREE/config/atmosphera/settings/inputMethod.json" "$TREE/at-removal"
    case "$CRASH" in
      before) kill -KILL "$shell"; exit 1 ;;
      after) /usr/bin/rm "$@"; kill -KILL "$shell"; exit 0 ;;
      refuse) exit 42 ;;
      relabel) touch "$TREE/removing"; until [ -e "$TREE/relabelled" ]; do sleep .05; done; exit 42 ;;
      report) /usr/bin/rm "$@"; exit 42 ;;
    esac ;;
esac
exec /usr/bin/rm "$@"'''

SHELL = r'''
  readonly property var im: Settings.data.inputMethod
  function keys() { return Array.from(im.switches, sw => Array.from(sw.keys)); }
  function report(count, error) {
    // Everything the shell still wants to write is on disk before it ends.
    Settings.saveImmediate(() => {
      console.log("IMPORT|" + JSON.stringify({count: count, error: error, keys: keys(), checked: im.legacyI18nChecked, kept: InputMethodBinds.customI18nFile}));
      finish();
    });
  }
  SettingsBootstrap { id: bootstrap }
  // The user names a switch while the file is being removed.
  Process {
    running: Quickshell.env("CRASH") === "relabel"
    command: ["sh", "-c", "until [ -e \"$TREE/removing\" ]; do sleep .05; done"]
    onExited: {
      im.switches = Array.from(im.switches, (sw, i) => ({keys: Array.from(sw.keys), target: sw.target, mode: sw.mode, label: i ? sw.label : "Mine"}));
      Settings.saveImmediate(() => Quickshell.execDetached(["touch", Quickshell.env("TREE") + "/relabelled"]));
    }
  }
  Timer {
    interval: 20
    repeat: true
    running: bootstrap.ready
    property bool asked: false
    onTriggered: {
      if (!Settings.isLoaded)
        return;
      if (Quickshell.env("MODE") === "import") {
        stop();
        InputMethodBinds.importLegacyI18n(report);
      } else if (!asked) {
        asked = true;
        InputMethodBinds.checkLegacy();
      } else if (!InputMethodBinds._legacyBusy) {
        stop();
        report(-1, "");
      }
    }
  }
'''


class LegacyImportTest(TreeTest):
    def profile(self, text=None, **section):
        tree = self.tree()
        tree.product_shell()
        tree.write("Services/Compositor/NiriSessionIpc.qml", IPC)
        tree.singleton("Services/Compositor/CompositorService.qml",
                       "readonly property bool isNiri: true\nreadonly property bool isHyprland: false\nreadonly property bool isMango: false")
        tree.singleton("Services/Keyboard/InputMethodService.qml",
                       "readonly property bool fcitx5Available: true\nreadonly property var availableIMs: []\n"
                       "function whenListsReady(done) { done(''); }\nfunction switchRefusal() { return ''; }\n"
                       "function validateCombo() { return ''; }\nfunction validateSwitch() { return ''; }")
        tree.singleton("Services/UI/ToastService.qml", "function showNotice() {}")
        tree.program("rm", RM)
        tree.program("niri", '[ "$1" = validate ] || exit 3')
        tree.shell("import qs.Commons\nimport qs.Services.Keyboard", SHELL)
        tree.write("config/niri/config.kdl", "")
        tree.write(FILE, text or (self.source / "Configs/niri/atmosphera-i18n.kdl").read_text())
        tree.write(SECTION, json.dumps(dict(launchFcitx5=False) | section))
        return tree

    def start(self, tree, mode, **extra):
        """Run the shell once; None when it was killed before it could report."""
        _status, log = tree.run(seconds=40, session=True, MODE=mode, NIRI_SOCKET="fixture", XDG_CURRENT_DESKTOP="niri", **extra)
        rows = [line.split("IMPORT|", 1)[1] for line in log.splitlines() if "IMPORT|" in line]
        self.assertEqual(bool(rows), "CASES DONE" in log, log)
        self.assertIsNone(ERRORS.search(log), log)
        return json.loads(rows[0]) if rows else None

    def saved(self, tree, name=SECTION):
        """The keys of the switches on disk."""
        return [switch["keys"] for switch in json.loads((tree.root / name).read_text()).get("switches", [])]

    def cases(self):
        return (("start", None, SHIPPED_KEYS, dict(legacyI18nChecked=False)),
                ("import", EDITED, EDITED_KEYS, dict(legacyI18nChecked=True)))

    def assertImported(self, tree, keys):
        self.assertEqual(self.saved(tree), keys)
        self.assertFalse((tree.root / FILE).exists(), "the legacy file is still there")
        self.assertTrue(json.loads((tree.root / SECTION).read_text())["legacyI18nChecked"])

    def test_the_switches_are_on_disk_before_the_file_goes(self):
        for mode, text, keys, section in self.cases():
            with self.subTest(mode=mode):
                tree = self.profile(text, **section)
                result = self.start(tree, mode)
                self.assertEqual((result["error"], result["keys"], result["kept"]), ("", keys, False))
                self.assertEqual(self.saved(tree, "at-removal"), keys, "the file was removed before the switches were saved")
                self.assertImported(tree, keys)

    def test_a_shell_killed_at_the_removal_loses_nothing(self):
        for mode, text, keys, section in self.cases():
            for crash in ("before", "after"):
                with self.subTest(mode=mode, crash=crash):
                    tree = self.profile(text, **section)
                    self.assertIsNone(self.start(tree, mode, CRASH=crash))
                    self.assertEqual((tree.root / FILE).exists(), crash == "before")
                    self.assertEqual(self.saved(tree), keys, "neither the file nor the settings hold the shortcuts")
                    result = self.start(tree, mode if crash == "before" else "start")
                    self.assertEqual((result["error"], result["keys"], result["kept"]), ("", keys, False))
                    if crash == "before":
                        self.assertIn(result["count"], (-1, 2))
                        self.assertImported(tree, keys)

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_a_failed_save_keeps_the_file(self):
        for mode, text, keys, section in self.cases():
            with self.subTest(mode=mode):
                tree = self.profile(text, **section)
                original = (tree.root / FILE).read_bytes()
                settings = (tree.root / SECTION).parent
                (settings / "plugins").mkdir()
                settings.chmod(0o500)
                try:
                    self.start(tree, mode)
                finally:
                    settings.chmod(0o700)
                self.assertEqual((tree.root / FILE).read_bytes(), original)
                result = self.start(tree, mode)
                self.assertEqual((result["error"], result["keys"]), ("", keys))
                self.assertImported(tree, keys)

    def rows(self):
        """The user's own switches before an import: none, or one."""
        return [], [dict(keys=["Super+M"], target="mozc", mode="toggle", label="Own")]

    def test_a_refused_removal_takes_the_switches_back(self):
        for own in self.rows():
            with self.subTest(own=len(own)):
                tree = self.profile(EDITED, legacyI18nChecked=True, switches=own)
                result = self.start(tree, "import", CRASH="refuse")
                self.assertIn("not removed", result["error"])
                keys = [switch["keys"] for switch in own]
                self.assertEqual((result["count"], result["keys"], self.saved(tree)), (0, keys, keys))
                self.assertEqual((tree.root / FILE).read_text(), EDITED)
                self.assertIn("atmosphera-i18n.kdl", (tree.root / "config/niri/atmosphera-session.kdl").read_text())

    def test_a_refused_removal_keeps_a_switch_named_meanwhile(self):
        for own in self.rows():
            with self.subTest(own=len(own)):
                tree = self.profile(EDITED, legacyI18nChecked=True, switches=own)
                result = self.start(tree, "import", CRASH="relabel")
                self.assertIn("not removed", result["error"])
                labels = [switch["label"] for switch in json.loads((tree.root / SECTION).read_text()).get("switches", [])]
                self.assertEqual(labels, ["Mine"] + ["Russian", "Japanese"][1 - len(own):])
                self.assertEqual((tree.root / FILE).read_text(), EDITED)

    def test_a_removal_that_only_reports_failure_counts(self):
        tree = self.profile(EDITED, legacyI18nChecked=True)
        result = self.start(tree, "import", CRASH="report")
        self.assertEqual((result["count"], result["error"]), (2, ""))
        self.assertImported(tree, EDITED_KEYS)

    def test_other_switches_keep_the_shipped_file(self):
        own = dict(keys=["Super+M"], target="mozc", mode="toggle", label="")
        tree = self.profile(legacyI18nChecked=False, switches=[own])
        result = self.start(tree, "start")
        self.assertEqual((result["keys"], result["kept"], result["checked"]), ([["Super+M"]], True, True))
        self.assertTrue((tree.root / FILE).exists())

    def test_a_key_of_another_switch_is_left_alone(self):
        own = dict(keys=["Super+Space"], target="mozc", mode="toggle", label="")
        tree = self.profile(EDITED, legacyI18nChecked=True, switches=[own])
        result = self.start(tree, "import")
        self.assertEqual((result["count"], result["error"]), (1, ""))
        self.assertEqual(json.loads((tree.root / SECTION).read_text())["switches"][0], own)
        self.assertImported(tree, [["Super+Space"], ["Super+J"]])


if __name__ == "__main__":
    main()
