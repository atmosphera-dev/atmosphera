#!/usr/bin/env python3
"""Guest-only: a committed paste types only into its own, still focused window.

The clipboard programs are stand-ins and the copy is held open, so focus can
change between the copy and the keys. launcher-paste-regression.py covers real
windows and keys.
"""
from qml_tree import TreeTest, main

IMPORTS = "import qs.Commons\nimport qs.Services.Compositor\nimport qs.Services.Keyboard\nimport qs.Services.UI"
PAYLOAD = "it's \"$(touch $TREE/ran)\""

SHELL = r'''
  readonly property string change: Quickshell.env("CHANGE")
  readonly property bool entry: Quickshell.env("KIND") === "clipboard"
  property var session: null
  property int step: 0
  property double releasedAt: 0
  QtObject { id: launcherWindow; property bool active: true; property bool visible: true }
  Component.onCompleted: ClipboardService.autoWatch = false

  function commit() {
    session = LauncherActionService.beginSession(null);
    LauncherActionService.attachWindow(session, launcherWindow);
    if (entry)
      LauncherActionService.pasteClipboard("5", "text/plain", session);
    else
      LauncherActionService.pasteText(Quickshell.env("PAYLOAD"), session);
    LauncherActionService.finishSession(session);
    launcherWindow.active = false;
    releasedAt = Date.now();
  }
  function applyChange() {
    if (change === "focus")
      CompositorService.focus(2);
    else if (change === "none focused")
      CompositorService.focus(null);
    else if (change === "closed")
      CompositorService.close(1);
    else if (change === "new session")
      LauncherActionService.beginSession(null);
  }
  Process {
    id: files
    property bool done: false
    property string text: ""
    command: ["sh", "-c", "cd \"$TREE\"; ls; echo ---; cat typed 2>/dev/null; echo ---; cat copied 2>/dev/null"]
    stdout: StdioCollector { id: listing }
    onExited: { text = listing.text; done = true; }
  }
  Process { id: release; command: ["rm", Quickshell.env("TREE") + "/hold-copy"] }
  Timer { id: quiet; property bool fired: false; interval: 400; onTriggered: fired = true }
  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      if (!files.done) {
        if (!files.running)
          files.running = true;
        return;
      }
      files.done = false;
      const [names, typed, copied] = files.text.split("---\n");
      if (step === 0 && ClipboardService.cliphistAvailable) {
        step = 1;
        commit();
      } else if (step === 1 && names.split("\n").includes("copying")) {
        step = 2;
        applyChange();
      } else if (step === 2 && (change !== "deadline" || Date.now() > releasedAt + LauncherActionService.pasteDeadlineMs)) {
        step = 3;
        release.running = true;
      } else if (step === 3 && copied !== "" && !ClipboardService.pasting && !quiet.running) {
        // Nothing typed is only known after an observation interval.
        if (!quiet.fired)
          return quiet.start();
        const own = LauncherActionService.pasteSessions.filter(item => item === root.session).length;
        check("content is on the clipboard", copied, entry ? "stored entry" : Quickshell.env("PAYLOAD"));
        check("keys", typed, change === "nothing" ? "-M ctrl -M shift v\n" : "");
        check("the session retired", [own, LauncherActionService.pending.length, LauncherActionService.releasingSessions.length], [0, 0, 0]);
        finish();
      }
    }
  }
'''


class PasteTargetTest(TreeTest):
    def service(self):
        tree = self.tree()
        tree.product("Services/Keyboard/ClipboardService.qml", "Services/UI/LauncherActionService.qml",
                     "Services/UI/LauncherPasteSession.qml", "Helpers")
        tree.singleton("Commons/Settings.qml", '''
          readonly property var data: ({appLauncher: {enableClipboardHistory: true, clipboardWatchTextCommand: "",
                                        clipboardWatchImageCommand: ""}})''')
        tree.singleton("Commons/Logger.qml", 'function d() {} function i() {} function e() {}\n'
                       'function w(...words) { console.log("WARN", words.join(" ")); }')
        tree.singleton("Commons/I18n.qml", "function tr(key) { return key; }")
        tree.singleton("Commons/Time.qml", "readonly property int timestamp: 1000")
        tree.singleton("Services/UI/ToastService.qml", "function showWarning() {}")
        tree.singleton("Services/UI/SettingsPanelService.qml", "function openToEntry() {}")
        tree.singleton("Services/Compositor/CompositorService.qml", '''
          property var focused: ({id: 1})
          property ListModel windows: ListModel {}
          Component.onCompleted: { windows.append({id: 1}); windows.append({id: 2}); }
          signal activeWindowChanged
          signal windowListChanged
          function getFocusedWindow() { return focused; }
          function focus(id) { focused = id === null ? null : {id: id}; activeWindowChanged(); }
          function close(id) { windows.remove(0); focus(2); windowListChanged(); }''')
        tree.write("Scripts/python/src/clipboard/watch-cliphist.py", "import sys\nsys.stdin.read()\n")
        tree.write("hold-copy", "")
        tree.program("cliphist", '[ "$1" = decode ] && [ "$2" = 5 ] && printf "stored entry"; exit 0')
        tree.program("wl-copy", 'cat > "$TREE/incoming"; [ "$1" = -- ] && printf %s "$2" > "$TREE/incoming"; touch "$TREE/copying"\n'
                     'while [ -e "$TREE/hold-copy" ]; do sleep .02; done; mv "$TREE/incoming" "$TREE/copied"')
        tree.program("wtype", 'echo "$*" >> "$TREE/typed"')
        return tree

    def test_changes_between_copy_and_keys(self):
        for kind in ("text", "clipboard"):
            for change in ("nothing", "focus", "none focused", "closed", "new session", "deadline"):
                with self.subTest(kind=kind, change=change):
                    tree = self.service()
                    tree.shell(IMPORTS, SHELL)
                    self.assertShellPasses(tree, KIND=kind, CHANGE=change, PAYLOAD=PAYLOAD)
                    self.assertFalse((tree.root / "ran").exists(), "pasted text ran as a command")


if __name__ == "__main__":
    main()
