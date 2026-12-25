#!/usr/bin/env python3
"""Guest-only: clipboard previews and caches belong to their history entry."""
from qml_tree import TreeTest, main

IMPORTS = "import qs.Commons\nimport qs.Services.Keyboard\nimport qs.Modules.Panels.Launcher"

# A history of files. "hold-ID" keeps a decode of that entry open until it is
# removed; every decode is logged when it starts and when it ends.
CLIPHIST = r'''
cd "$TREE/history" || exit 1
case "$1" in
list)
  if [ -e ../hold-list ]; then cp -r . "$TREE/listed-$$"; cd "$TREE/listed-$$"; echo "list" >> "$TREE/started"
    while [ -e "$TREE/hold-list" ]; do sleep .05; done; fi
  for id in $(ls | sort -rn); do printf '%s\t%s\n' "$id" "$(head -c 40 "$id" | head -1)"; done ;;
decode)
  id=$2; [ -n "$id" ] || read -r id
  content=$(cat "$id") || exit 1
  echo "$id" >> "$TREE/started"
  while [ -e "$TREE/hold-$id" ]; do sleep .05; done
  printf '%s' "$content"
  echo "$id" >> "$TREE/ended" ;;
delete) read -r id; rm -f "$id" ;;
wipe) rm -f -- * ;;
esac
'''

SHELL = r'''
  property int step: 0
  property var answers: ({})
  // Set by each test. Steps run in order, each once its condition holds.
  property var steps
  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      if (!files.done)
        return files.poll();
      files.done = false;
      if (root.step < root.steps.length && root.steps[root.step][0]())
        root.steps[root.step++][1]();
    }
  }
  Process {
    id: files
    property bool done: false
    property string text: ""
    command: ["sh", "-c", "cd \"$TREE\"; for f in started ended; do echo \"$f:$(cat $f 2>/dev/null | tr '\\n' ' ')\"; done"]
    stdout: StdioCollector { id: listing }
    onExited: { text = listing.text; done = true; }
    function poll() { if (!running) running = true; }
    function count(kind, id) {
      const line = text.split("\n").find(line => line.startsWith(kind + ":")) || "";
      return line.slice(kind.length + 1).split(" ").filter(word => word === id).length;
    }
  }
  function remove(name) { Quickshell.execDetached(["rm", "-f", Quickshell.env("TREE") + "/" + name]); }
  function hold(name) { holder.command = ["touch", Quickshell.env("TREE") + "/" + name]; holder.running = true; }
  Process { id: holder }
  function ids() { return ClipboardService.items.map(item => item.id); }
  function answer(name) { return content => root.answers[name] = content; }
  ClipboardPreview { id: preview; width: 300; height: 300 }
  Component.onCompleted: ClipboardService.autoWatch = false
'''

PREVIEW = SHELL + r'''
  steps: [
    [() => ids().length === 2, () => {
      check("history order", ids(), ["2", "1"]);
      captured.start();
    }],
    [() => captured.fired, () => preview.currentItem = {clipboardId: "2", preview: "newer", isImage: false}],
    [() => preview.fullContent !== "" && !preview.loadingFullContent, () => {
      check("the preview reads the selected entry", preview.fullContent, "newer entry in full");
      ClipboardService.contentCache = {};
      // Fast selection changes: each entry gets its own text.
      ClipboardService.decode("1", answer("one"));
      ClipboardService.decode("2", answer("two"));
      ClipboardService.decode("2", answer("two again"));
      ClipboardService.decode("77", answer("missing"));
    }],
    [() => Object.keys(root.answers).length === 4, () => {}],
    // A step of its own, so the files are read again after the last answer.
    [() => true, () => {
      check("each request gets its entry", [answers.one, answers.two, answers["two again"], answers.missing],
            ["older entry in full", "newer entry in full", "newer entry in full", ""]);
      check("each cache slot holds its entry", [ClipboardService.getContent("1"), ClipboardService.getContent("2"), ClipboardService.getContent("77")],
            ["older entry in full", "newer entry in full", null]);
      check("an entry is decoded once per run", files.count("started", "2"), 2);
      finish();
    }]
  ]
  // Long enough for a read of the current clipboard to have landed.
  Timer { id: captured; property bool fired: false; interval: 500; onTriggered: fired = true }
'''


RETIRE = SHELL + r'''
  readonly property string action: Quickshell.env("ACTION")
  function retire() {
    if (action === "delete")
      ClipboardService.deleteById("2");
    else if (action === "wipe")
      ClipboardService.wipeAll();
    else
      Settings.data.appLauncher.enableClipboardHistory = false;
  }
  steps: [
    [() => ids().length === 2, () => { hold("hold-2"); }],
    [() => !holder.running, () => {
      ClipboardService.decode("2", answer("text"));
      ClipboardService.decodeToDataUrl("2", "image/png", answer("image"));
      ClipboardService.decodeToDataUrl("2", "image/png", answer("image again"));
    }],
    [() => files.count("started", "2") === 2, () => { retire(); }],
    [() => Object.keys(root.answers).length === 3, () => {
      check("waiting callers are told", [answers.text, answers.image, answers["image again"]], ["", "", ""]);
      remove("hold-2");
    }],
    [() => files.count("ended", "2") === 2, () => late.start()],
    [() => late.fired && (action === "disable" || !ids().includes("2")), () => {
      check("late text is dropped", ClipboardService.getContent("2"), null);
      check("late image is dropped", ClipboardService.getImageData("2") || null, null);
      check("remaining entries", ids(), action === "delete" ? ["1"] : []);
      if (action === "disable")
        return finish();
      ClipboardService.decodeToDataUrl("1", "image/png", answer("next"));
    }],
    // The image queue goes on after a dropped job.
    [() => root.answers.next !== undefined, () => {
      check("the next image decodes", answers.next !== "", action === "delete");
      finish();
    }]
  ]
  Timer { id: late; property bool fired: false; interval: 300; onTriggered: fired = true }
'''

STALE_LIST = SHELL + r'''
  property var published: []
  Connections {
    target: ClipboardService
    function onListCompleted() { root.published.push(root.ids().join(",")); }
  }
  steps: [
    [() => ids().length === 2, () => { hold("hold-list"); }],
    [() => !holder.running, () => { published = []; ClipboardService.list(100); }],
    [() => files.count("started", "list") === 1, () => ClipboardService.deleteById("2")],
    [() => ClipboardService.revision > 0, () => remove("hold-list")],
    [() => published.length > 0 && !ClipboardService.loading, () => {
      check("a list from before the delete is not shown", published, ["1"]);
      finish();
    }]
  ]
'''


class ClipboardHistoryTest(TreeTest):
    def service(self, entries):
        tree = self.tree()
        tree.product("Services/Keyboard/ClipboardService.qml", "Modules/Panels/Launcher/ClipboardPreview.qml", "Helpers")
        tree.singleton("Commons/Settings.qml", '''
          readonly property QtObject launcher: QtObject {
            property bool enableClipboardHistory: true
            property bool clipboardWrapText: true
            property string clipboardWatchTextCommand: ""
            property string clipboardWatchImageCommand: ""
          }
          readonly property var data: ({appLauncher: launcher, ui: {fontFixed: "monospace"}})''')
        tree.singleton("Commons/Style.qml", '''
          readonly property int margin2L: 1
          readonly property int marginS: 1
          readonly property int baseWidgetSize: 10
          readonly property int fontSizeS: 8
          readonly property int fontSizeM: 9''')
        tree.singleton("Commons/AtmoColor.qml", 'readonly property color mOnSurface: "white"\n'
                       'readonly property color mOnSurfaceVariant: "white"')
        tree.singleton("Commons/Logger.qml", 'function d() {} function i() {} function e() {}\n'
                       'function w(...words) { console.log("WARN", words.join(" ")); }')
        tree.singleton("Commons/I18n.qml", "function tr(key) { return key; }")
        tree.singleton("Commons/Time.qml", "readonly property int timestamp: 1000")
        tree.singleton("Services/UI/ToastService.qml", "function showWarning() {}")
        tree.write("Widgets/NText.qml", "import QtQuick\nText { property real pointSize: 8 }")
        tree.write("Widgets/NDivider.qml", "import QtQuick\nItem {}")
        tree.write("Widgets/NScrollView.qml", "import QtQuick\nItem { property int horizontalPolicy: 0; property real availableWidth: width }")
        tree.write("Widgets/NImageRounded.qml", "import QtQuick\nItem { property real radius: 0; property string imagePath: \"\"; "
                   "property int imageFillMode: 0; property var imageResult: ({width: 1, height: 1}) }")
        tree.write("Scripts/python/src/clipboard/watch-cliphist.py", "import sys\nsys.stdin.read()\n")
        tree.program("cliphist", CLIPHIST)
        tree.program("wl-paste", "printf 'whatever is on the clipboard now'")
        for name, content in entries.items():
            tree.write(f"history/{name}", content)
        return tree

    def test_preview_reads_its_own_entry(self):
        tree = self.service({"1": "older entry in full", "2": "newer entry in full"})
        tree.shell(IMPORTS, PREVIEW)
        self.assertShellPasses(tree)

    def test_late_decodes_are_dropped(self):
        for action in ("delete", "wipe", "disable"):
            with self.subTest(action):
                tree = self.service({"1": "first", "2": "second"})
                tree.shell(IMPORTS, RETIRE)
                self.assertShellPasses(tree, ACTION=action)

    def test_a_list_from_before_a_delete_is_dropped(self):
        tree = self.service({"1": "first", "2": "second"})
        tree.shell(IMPORTS, STALE_LIST)
        self.assertShellPasses(tree)


if __name__ == "__main__":
    main()
