#!/usr/bin/env python3
"""Guest-only: a refresh while a wallpaper folder is read replaces the scan."""
from qml_tree import TreeTest, main

IMPORTS = "import qs.Commons\nimport qs.Services.UI"

UNITS = r'''
  Component.onCompleted: {
    const finished = Scan.createTicket();
    const child = {running: true};
    Scan.adoptProcess(finished, child);
    check("finishing settles once", [Scan.settleTicket(finished), Scan.settleTicket(finished)], [true, false]);
    Scan.cancelTicket(finished);
    check("a finished find is not touched", [finished.process, child.running], [null, true]);

    const early = Scan.createTicket();
    Scan.settleTicket(early);
    Scan.adoptProcess(early, child);
    check("a find that ended while starting is not kept", early.process, null);

    const cancelled = Scan.createTicket();
    Scan.adoptProcess(cancelled, child);
    Scan.cancelTicket(cancelled);
    check("cancelling stops the find", [child.running, cancelled.process], [false, null]);
    check("a cancelled find has no result", Scan.settleTicket(cancelled), false);
    finish();
  }
'''

# The first find of the folder's files is held open until the test releases it.
SHELL = r'''
  readonly property string folder: Quickshell.env("TREE") + "/pictures"
  readonly property string scenario: Quickshell.env("SCENARIO")
  property int step: 0
  property var publications: []
  Connections {
    target: WallpaperLibrary
    function onEntriesChanged(name, count) { root.publications.push(count); }
  }
  Component.onCompleted: {
    if (scenario === "browse only") {
      WallpaperLibrary.scanDirectoryWithDirs("one", folder, result => {
        check("folder contents", [result.files.map(name), result.directories.map(name)], [["a.png", "b.png"], ["sub"]]);
        WallpaperLibrary.scanDirectoryWithDirs("one", folder + "/missing", result => {
          check("a missing folder is empty", result, {files: [], directories: []});
          finish();
        });
      });
      return;
    }
    WallpaperLibrary.refreshScreen("one");
  }
  function name(path) { return path.split("/").pop(); }
  Process {
    id: files
    property bool done: false
    property string text: ""
    command: ["sh", "-c", "cat \"$TREE/finds\" 2>/dev/null"]
    stdout: StdioCollector { id: listing }
    onExited: { text = listing.text; done = true; }
    function seen(word) { return text.split("\n").filter(line => line === word).length; }
  }
  Process { id: release; command: ["rm", "-f", Quickshell.env("TREE") + "/hold"] }
  Timer { id: quiet; property bool fired: false; interval: 400; onTriggered: fired = true }
  Timer {
    interval: 20
    repeat: true
    running: root.scenario !== "browse only"
    onTriggered: {
      if (!files.done) {
        if (!files.running)
          files.running = true;
        return;
      }
      files.done = false;
      // The folder list is complete, the file list is still being read.
      if (step === 0 && files.seen("directories done") === 1 && files.seen("files held") === 1) {
        step = 1;
        settled.start();
      } else if (step === 1 && settled.fired) {
        step = 2;
        check("still scanning", [WallpaperLibrary.scanning, publications], [true, []]);
        for (let i = 0; i < (scenario === "several refreshes" ? 3 : 1); i++)
          scenario === "navigate" ? WallpaperLibrary.setBrowsePath("one", folder + "/sub") : WallpaperLibrary.refresh();
        release.running = true;
      } else if (step === 2 && publications.length > 0 && !quiet.running) {
        if (!quiet.fired)
          return quiet.start();
        const rows = WallpaperLibrary.paths("one").map(name).filter(name => name.endsWith(".png"));
        check("the new scan is shown", rows, scenario === "navigate" ? ["inner.png"] : ["a.png", "b.png"]);
        check("one publication", publications.length, 1);
        check("scanning ended", [WallpaperLibrary.scanningCount, WallpaperLibrary.scanning], [0, false]);
        finish();
      }
    }
  }
  // The finished folder process is destroyed before the refresh.
  Timer { id: settled; property bool fired: false; interval: 200; onTriggered: fired = true }
'''


class WallpaperScanTest(TreeTest):
    def service(self):
        tree = self.tree()
        tree.product("Services/UI/WallpaperLibrary.qml", "Helpers")
        tree.singleton("Commons/Settings.qml", '''
          readonly property var data: ({wallpaper: {viewMode: "browse", showHiddenFiles: false, sortOrder: "name", favorites: []},
                                        colorSchemes: {darkMode: true}})''')
        tree.singleton("Commons/Logger.qml", 'function d() {} function i() {} function e() {}\n'
                       'function w(...words) { console.log("WARN", words.join(" ")); }')
        tree.singleton("Services/UI/WallpaperService.qml",
                       'function getMonitorDirectory() { return Quickshell.env("TREE") + "/pictures"; }')
        tree.singleton("Services/UI/ImageCacheService.qml", 'readonly property var imageFilters: ["*.png"]')
        for picture in ("a.png", "b.png", "sub/inner.png"):
            tree.write("pictures/" + picture, "")
        tree.program("find", r'''
case " $* " in
*" d "*) /usr/bin/find "$@"; status=$?; echo "directories done" >> "$TREE/finds"; exit $status ;;
esac
if [ -e "$TREE/hold" ] && ! [ -e "$TREE/held" ]; then
  touch "$TREE/held"; echo "files held" >> "$TREE/finds"
  while [ -e "$TREE/hold" ]; do sleep .02; done
fi
exec /usr/bin/find "$@"''')
        return tree

    def test_rules(self):
        tree = self.tree()
        tree.product("Helpers/WallpaperScan.js")
        tree.shell('import "Helpers/WallpaperScan.js" as Scan', UNITS)
        self.assertShellPasses(tree)

    def test_refresh_while_reading_a_folder(self):
        for scenario in ("refresh", "several refreshes", "navigate", "browse only"):
            with self.subTest(scenario):
                tree = self.service()
                if scenario != "browse only":
                    tree.write("hold", "")
                # refresh() visits the real outputs; offscreen has none named "one".
                library = tree.root / "Services/UI/WallpaperLibrary.qml"
                text = library.read_text()
                self.assertEqual(text.count("Quickshell.screens"), 1)
                library.write_text(text.replace("Quickshell.screens", '[{name: "one"}]'))
                tree.shell(IMPORTS, SHELL)
                self.assertShellPasses(tree, SCENARIO=scenario)


if __name__ == "__main__":
    main()
