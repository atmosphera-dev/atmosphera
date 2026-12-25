#!/usr/bin/env python3
"""Guest-only: emoji text and paths are data, and usage history survives failures."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from qml_tree import TreeTest, main

ODD = "it's \"$(touch $TREE/ran)\" `touch $TREE/ran` \\n $HOME\n\u00e9\U0001f600"
IMPORTS = "import qs.Commons\nimport qs.Services.Keyboard"
ODD_JS = json.dumps(ODD)

UNITS = r'''
  Component.onCompleted: {
    const plain = value => JSON.parse(JSON.stringify(value));
    for (const text of ["", "{", "[]", "null", "3"])
      check("no history in " + JSON.stringify(text), plain(EmojiHistory.parse(text)), {});
    const stored = EmojiHistory.parse('{"a":{"count":2,"lastUsed":5},"__proto__":{"count":1,"lastUsed":1}}');
    check("every stored key is kept", Object.keys(stored), ["a", "__proto__"]);
    const joined = EmojiHistory.replay(stored, [{emoji: "a", at: 7}, {emoji: "b", at: 8}, {emoji: "a", at: 9}]);
    check("early uses join the stored history", [joined.a, joined.b], [{count: 4, lastUsed: 9}, {count: 1, lastUsed: 8}]);
    check("the stored history is not changed", stored.a, {count: 2, lastUsed: 5});
    finish();
  }
'''

# Each step waits for what the disk or the clipboard program holds.
STEPS = r'''
  property int step: 0
  property string expected: ""
  property string observed: ""
  readonly property string steps: Quickshell.env("STEPS")
  Component.onCompleted: {
    if (steps === "copy")
      EmojiService.copy(%(odd)s);
    else
      EmojiService.recordUsage("early");
  }
  Process {
    id: reader
    command: ["cat", root.steps === "copy" ? Quickshell.env("TREE") + "/copied" : EmojiService.usageFilePath]
    stdout: StdioCollector { id: content }
    onExited: root.observe(content.text)
  }
  Timer {
    interval: 50
    repeat: true
    running: true
    onTriggered: if (!reader.running) reader.running = true
  }
  function counts(text) {
    try {
      const history = JSON.parse(text);
      return Object.keys(history).map(key => key + "=" + history[key].count).sort().join(",");
    } catch (error) {
      return "";
    }
  }
  function observe(text) {
    if (steps === "copy") {
      if (text !== "") {
        check("the exact text is copied", text, %(odd)s);
        finish();
      }
      return;
    }
    const saved = counts(text);
    if (step === 0 && saved.includes("early=1")) {
      check("early uses join the stored history", saved, Quickshell.env("FIRST"));
      step = 1;
      EmojiService.recordUsage(%(odd)s);
    } else if (step === 1 && saved.split(",").length > Quickshell.env("FIRST").split(",").length) {
      check("odd text is a history key", JSON.parse(text)[%(odd)s].count, 1);
      finish();
    }
  }
''' % {"odd": ODD_JS}

SAVE_RETRY = r'''
  property bool failed: false
  property bool repaired: false
  Component.onCompleted: EmojiService.recordUsage("kept")
  Connections {
    target: Receipt
    function onWarningsChanged() {
      if (root.failed || !Receipt.warnings.some(line => line.includes("not saved")))
        return;
      root.failed = true;
      check("a failed save keeps the use", EmojiService.usageCounts.kept.count, 1);
      repair.running = true;
    }
  }
  // The same text has to be written again once the folder accepts files.
  Process {
    id: repair
    command: ["chmod", "755", Quickshell.env("TREE") + "/cache"]
    onExited: root.repaired = true
  }
  Process {
    id: reader
    command: ["cat", EmojiService.usageFilePath]
    stdout: StdioCollector { id: content }
    onExited: {
      if (!content.text.includes("kept"))
        return;
      check("saved after a failure", [root.failed, JSON.parse(content.text).kept.count, JSON.parse(content.text).old.count], [true, 1, 6]);
      finish();
    }
  }
  Timer {
    interval: 100
    repeat: true
    running: root.repaired
    onTriggered: if (!reader.running) reader.running = true
  }
'''

UNREADABLE = r'''
  Component.onCompleted: EmojiService.recordUsage("waiting")
  Connections {
    target: Receipt
    function onWarningsChanged() {
      if (!Receipt.warnings.some(line => line.includes("not read")))
        return;
      check("the use is remembered", EmojiService.usageCounts.waiting.count, 1);
      settle.start();
    }
  }
  // Longer than the save debounce: an unknown history must not be overwritten.
  Timer {
    id: settle
    interval: 2500
    onTriggered: finish()
  }
'''


class EmojiHistoryTest(TreeTest):
    def service(self, history=None, directory="cache"):
        tree = self.tree()
        tree.product("Services/Keyboard/EmojiService.qml", "Helpers", "Scripts/python/src/keyboard")
        tree.singleton("Commons/Settings.qml", f'''
          readonly property string configDir: Quickshell.env("TREE") + "/config/"
          readonly property string cacheDir: Quickshell.env("TREE") + "/" + {json.dumps(directory)} + "/"''')
        tree.singleton("Commons/Receipt.qml", "property var warnings: []")
        tree.singleton("Commons/Logger.qml", "function d() {} function i() {}\nfunction e(...words) { w(...words); }\n"
                       "function w(...words) { Receipt.warnings = Receipt.warnings.concat([words.join(' ')]); }")
        tree.write("Assets/Launcher/emoji.json", "[]")
        tree.program("wl-copy", 'cat > "$TREE/copied.new" && mv "$TREE/copied.new" "$TREE/copied"')
        path = tree.root / directory / "emoji_usage.json"
        if history is not None:
            tree.write(f"{directory}/emoji_usage.json", history)
        return tree, path

    def test_rules(self):
        tree = self.tree()
        tree.product("Helpers/EmojiData.js", "Helpers/EmojiHistory.js")
        tree.shell('import "Helpers/EmojiHistory.js" as EmojiHistory', UNITS)
        self.assertShellPasses(tree)

    def test_copy_is_literal(self):
        tree, _path = self.service()
        tree.shell(IMPORTS, STEPS)
        self.assertShellPasses(tree, STEPS="copy")
        self.assertFalse((tree.root / "ran").exists(), "emoji text ran as a command")

    def test_missing_history_in_an_odd_folder(self):
        tree, path = self.service(directory="it's $(touch ran) \"x\"")
        tree.shell(IMPORTS, STEPS)
        self.assertShellPasses(tree, STEPS="history", FIRST="early=1")
        self.assertEqual(json.loads(path.read_text())[ODD]["count"], 1)
        self.assertEqual([entry.name for entry in path.parent.iterdir()], ["emoji_usage.json"])

    def test_early_use_joins_stored_history(self):
        tree, path = self.service(json.dumps({"old": {"count": 6, "lastUsed": 1}, "early": {"count": 0, "lastUsed": 0}}))
        tree.shell(IMPORTS, STEPS)
        self.assertShellPasses(tree, STEPS="history", FIRST="early=1,old=6")
        self.assertEqual(json.loads(path.read_text())[ODD]["count"], 1)

    def test_failed_save_is_retried(self):
        history = json.dumps({"old": {"count": 6, "lastUsed": 1}})
        tree, path = self.service(history)
        path.parent.chmod(0o555)
        self.addCleanup(path.parent.chmod, 0o755)
        tree.shell(IMPORTS, SAVE_RETRY)
        self.assertShellPasses(tree, seconds=30)

    def test_unreadable_history_is_not_overwritten(self):
        history = json.dumps({"old": {"count": 6, "lastUsed": 1}})
        tree, path = self.service(history)
        path.chmod(0o200)
        tree.shell(IMPORTS, UNREADABLE)
        self.assertShellPasses(tree, seconds=30)
        path.chmod(0o600)
        self.assertEqual(path.read_text(), history)


class EnsureHistoryTest(unittest.TestCase):
    def setUp(self):
        helper = TreeTest.source / "Scripts/python/src/keyboard/ensure-emoji-history.py"
        spec = importlib.util.spec_from_file_location("ensure_emoji_history", helper)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.ensure = module.ensure_history
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "new folder" / "history.json"

    def test_creates_then_leaves_alone(self):
        self.assertEqual(self.ensure(self.path), "created")
        self.assertEqual(self.path.read_text(), "{}")
        self.path.write_text("kept")
        self.assertEqual(self.ensure(self.path), "existing")
        self.assertEqual(self.path.read_text(), "kept")

    def test_a_dangling_link_or_folder_is_not_replaced(self):
        self.path.parent.mkdir()
        self.path.symlink_to("nowhere")
        self.assertEqual(self.ensure(self.path), "existing")
        self.assertTrue(self.path.is_symlink())
        folder = self.path.parent / "folder"
        folder.mkdir()
        self.assertEqual(self.ensure(folder), "existing")


if __name__ == "__main__":
    main()
