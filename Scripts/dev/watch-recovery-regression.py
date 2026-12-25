#!/usr/bin/env python3
"""Guest-only: a watching helper that can't be started or that ends, and a read that fails, are tried again."""
import os
import shutil
import sys

from qml_tree import TreeTest, main

# What a shell needs when PATH has nothing but the tree's own programs.
TOOLS = ("dbus-run-session", "dbus-daemon", "timeout", "qs", "sh")
IMPORTS = '''import qs.Commons
import "Helpers" as Helpers
import "Helpers/OwnedProcess.js" as OwnedProcess
'''

# Each step is taken when the condition before it holds.
STEPS = r'''
  function warned(text) { return Receipt.warnings.filter(line => line.includes(text)).length; }
  function run(script, done) {
    OwnedProcess.run(root, ["sh", "-c", "PATH=$HOST_PATH; cd \"$TREE\"; " + script], null, function (result) {
      check("fixture step: " + script, result.success, true);
      if (done)
        done();
    });
  }
  function installPython() { run("mv later/python3 bin/python3"); }
  Timer {
    interval: 50
    repeat: true
    running: true
    onTriggered: {
      if (root.steps.length > 0 && root.steps[0][0]())
        root.steps.shift()[1]();
      if (root.steps.length > 0)
        return;
      stop();
      root.finish();
    }
  }
'''

RULES = r'''
  Helpers.RetryTimer { id: timer }
  function state() { return [timer.interval, timer.nextWait, timer.running]; }
  Component.onCompleted: {
    check("waits grow to their limit", [Waits.retryWaits(250, 8000), Waits.retryWaits(8000, 8000)], [{now: 250, next: 500}, {now: 8000, next: 8000}]);
    check("a shorter limit bounds the next wait", Waits.retryWaits(60000, 8000), {now: 8000, next: 8000});
    check("nothing runs without a failure", timer.running, false);
    timer.schedule(8000);
    check("the first wait is short", state(), [250, 500, true]);
    timer.schedule(8000);
    check("the next one is longer", state(), [500, 1000, true]);
    timer.schedule(600);
    check("up to the limit", state(), [600, 600, true]);
    timer.reset();
    check("a success starts over", [timer.running, timer.nextWait], [false, 250]);
    finish();
  }
'''

PROCESS = STEPS + r'''
  property var lines: []
  property int stops: 0
  property int before: 0
  Helpers.WatchProcess {
    id: watch
    command: [Quickshell.env("TREE") + "/bin/watcher"]
    stdout: SplitParser { onRead: line => root.lines = root.lines.concat([line]) }
    onStopped: root.stops++
  }
  property var steps: [
    [() => true, () => {
      check("an unwanted helper is not started", [watch.running, watch.retry.running, stops], [false, false, 0]);
      watch.wanted = true;
    }],
    [() => stops >= 2, () => {
      check("waits grow while it can't be started", watch.retry.nextWait >= 1000, true);
      run("mv later/watcher bin/watcher");
    }],
    [() => lines.length === 1, () => {
      check("starting is no proof that it works", watch.retry.nextWait >= 1000, true);
      watch.confirmWorking();
      check("a working helper has no retry waiting", [watch.retry.running, watch.retry.nextWait], [false, 250]);
      before = stops;
      watch.signal(9);
    }],
    [() => lines.length === 2, () => {
      check("an exit is reported once", stops - before, 1);
      watch.wanted = false;
    }],
    [() => !watch.running, () => {
      check("a helper that is no longer wanted stays away", watch.retry.running, false);
      watch.wanted = true;
    }],
    [() => lines.length === 3, () => {
      watch.wanted = false;
      watch.wanted = true;
    }],
    [() => lines.length === 4, () => {}]
  ]
'''

PLACES = STEPS + r'''
  property var steps: [
    [() => true, () => { FilePlaces.init(); FilePlaces.refresh(); }],
    [() => warned("Invalid places response") > 0, () => installPython()],
    [() => FilePlaces.places.some(place => place.kind === "home"), () => run("mkdir -p config/gtk-3.0; echo \"file://$HOME Added later\" > config/gtk-3.0/bookmarks")],
    [() => FilePlaces.favorites.some(place => place.name === "Added later"), () => {}]
  ]
'''

BINDS = STEPS + r'''
  property var steps: [
    [() => true, () => InputMethodBinds.init()],
    [() => InputMethodBinds.conflictFor("Super+A").includes("could not be read"), () => installPython()],
    [() => InputMethodBinds._watchReady, () => {}],
    [() => InputMethodBinds.conflictFor("Super+A") === "", () => {}]
  ]
'''

SNIPPETS = STEPS + r'''
  property var steps: [
    [() => true, () => NiriSnippetsService.init()],
    [() => warned("Could not discover snippets") > 0, () => installPython()],
    [() => NiriSnippetsService.entries.length === 1, () => {}]
  ]
'''

# The watch works throughout and has nothing to report, so only a retry can bring the list.
PLACES_READ = STEPS + r'''
  property var results: []
  property int seen: 0
  Connections {
    target: FilePlaces
    function onRefreshed() {
      root.results = root.results.concat([warned("Invalid places response") === root.seen]);
      root.seen = warned("Invalid places response");
    }
  }
  property var steps: [
    [() => true, () => FilePlaces.init()],
    [() => warned("Invalid places response") > 0 && !FilePlaces.loading, () => {
      check("a failed scan publishes nothing", FilePlaces.places, []);
      run("rm broken");
    }],
    [() => FilePlaces.places.some(place => place.kind === "home") && !FilePlaces.loading, () => {
      check("a published scan ends the retries", results[results.length - 1], true);
      run("mv bin/timeout later/timeout", () => FilePlaces.refresh());
    }],
    [() => results[results.length - 1] === false, () => {
      check("a scan that can't start is not left running", FilePlaces.loading, false);
      run("mv later/timeout bin/timeout");
    }],
    [() => results[results.length - 1] === true && !FilePlaces.loading, () => {}]
  ]
'''

SNIPPETS_READ = STEPS + r'''
  property var steps: [
    [() => true, () => NiriSnippetsService.init()],
    [() => warned("Could not discover snippets") > 1 && !NiriSnippetsService._listing, () => run("rm broken")],
    [() => NiriSnippetsService.entries.length === 1, () => {}]
  ]
'''

CLIPBOARD = STEPS + r'''
  property int lists: 0
  Connections {
    target: ClipboardService
    function onListCompleted() { root.lists++; }
  }
  property var steps: [
    [() => lists === 1 && ClipboardService.active, () => installPython()],
    [() => lists === 2, () => {}]
  ]
'''

PYTHON = r'''PATH=$HOST_PATH
case "$*" in
  -c*|*/snippets.py*) [ ! -e "$TREE/broken" ] || exit 1 ;;
esac
case "$*" in
  *watch-binds.py*|*watch-snippets.py*) echo '{"event":"ready"}'; exec cat > /dev/null ;;
  *watch-cliphist.py*) echo changed; exec cat > /dev/null ;;
  *effective-binds.py*)
    printf '{"owners":{},"entries":[],"unknown":"","writable":true,"directory":"%s","route":false,"fcitx5":true}\n' "$TREE/config/mango"
    exit ;;
  *snippets.py*) echo '[{"id":"one.kdl","name":"One"}]'; exit ;;
esac
exec "$HOST_PYTHON" "$@"'''


class WatchRecoveryTest(TreeTest):
    def service(self, *products):
        """A tree without python3 on PATH: it waits in later/ until a step installs it."""
        tree = self.tree()
        tree.product("Helpers", *products)
        for name in TOOLS:
            (tree.root / "bin" / name).symlink_to(shutil.which(name))
        tree.write("later/python3", "#!/bin/sh\n" + PYTHON + "\n").chmod(0o755)
        tree.singleton("Commons/Receipt.qml", "property var warnings: []")
        tree.singleton("Commons/Logger.qml", "function d() {}\nfunction i() {}\nfunction e() {}\n"
                       "function w(...words) { Receipt.warnings = Receipt.warnings.concat([words.join(' ')]); }")
        tree.singleton("Commons/I18n.qml", "function tr(key) { return key; }")
        tree.singleton("Services/UI/ToastService.qml", "function showNotice() {}\nfunction showWarning() {}")
        return tree

    def assertRecovers(self, tree):
        return self.assertShellPasses(tree, PATH=str(tree.root / "bin"), HOST_PATH=os.environ["PATH"], HOST_PYTHON=sys.executable)

    def places(self):
        tree = self.service("Services/Files/FilePlaces.qml", "Scripts/python/src/path_watch.py")
        tree.singleton("Services/Files/FileVolumes.qml", "property var volumes: []")
        tree.singleton("Services/Files/FileChooserMemory.qml", "property var recentEntries: []\nsignal refreshed")
        return tree

    def snippets(self):
        tree = self.service("Services/Compositor/NiriSnippetsService.qml")
        tree.singleton("Commons/Settings.qml", "readonly property var data: ({compositor: {niri: {enabledSnippets: []}}})")
        tree.singleton("Services/Compositor/NiriIpcStatus.qml", "readonly property bool isNiriSession: true")
        tree.singleton("Services/Compositor/NiriSessionInit.qml",
                       'property var skippedSnippets: ({})\nreadonly property string xdgConfigHome: Quickshell.env("XDG_CONFIG_HOME")')
        tree.singleton("Services/Keyboard/InputMethodBinds.qml", "function regenerate() {}")
        return tree

    def test_waits(self):
        tree = self.tree()
        tree.product("Helpers")
        tree.shell('import "Helpers" as Helpers\nimport "Helpers/RetryWaits.js" as Waits', RULES)
        self.assertShellPasses(tree)

    def test_a_helper_is_followed_while_wanted(self):
        tree = self.service()
        tree.write("later/watcher", "#!/bin/sh\necho started\nPATH=$HOST_PATH\nexec cat > /dev/null\n").chmod(0o755)
        tree.shell(IMPORTS, PROCESS)
        self.assertRecovers(tree)

    def test_places(self):
        tree = self.places()
        tree.shell(IMPORTS + "import qs.Services.Files", PLACES)
        self.assertRecovers(tree)

    def test_input_binds(self):
        tree = self.service("Services/Keyboard/InputMethodBinds.qml")
        tree.program("mmsg", "exit 0")
        tree.singleton("Commons/Settings.qml", '''
          readonly property string configDir: Quickshell.env("TREE") + "/config/atmosphera/"
          readonly property var data: ({inputMethod: {switches: [], nextKeys: [], legacyI18nChecked: true}, bindings: {environment: "none"}})''')
        tree.singleton("Services/Compositor/CompositorService.qml", "readonly property bool isNiri: false\n"
                       "readonly property bool isHyprland: false\nreadonly property bool isMango: true")
        tree.singleton("Services/Keyboard/InputMethodService.qml", "property bool fcitx5Available: true\nproperty var availableIMs: []")
        tree.shell(IMPORTS + "import qs.Services.Keyboard", BINDS)
        self.assertRecovers(tree)

    def test_snippets(self):
        tree = self.snippets()
        tree.shell(IMPORTS + "import qs.Services.Compositor", SNIPPETS)
        self.assertRecovers(tree)

    def test_a_failed_read_is_repeated(self):
        for tree, imports, body in ((self.places(), "import qs.Services.Files", PLACES_READ),
                                    (self.snippets(), "import qs.Services.Compositor", SNIPPETS_READ)):
            with self.subTest(imports):
                (tree.root / "later/python3").rename(tree.root / "bin/python3")
                tree.write("broken", "")
                tree.shell(IMPORTS + imports, body)
                self.assertRecovers(tree)

    def test_clipboard(self):
        tree = self.service("Services/Keyboard/ClipboardService.qml")
        tree.program("cliphist", '[ "$1" != list ] || printf "1\\tfirst\\n"')
        tree.singleton("Commons/Settings.qml", '''
          readonly property var data: ({appLauncher: {enableClipboardHistory: true, clipboardWatchTextCommand: "",
                                        clipboardWatchImageCommand: ""}})''')
        tree.singleton("Commons/Time.qml", "readonly property int timestamp: 1000")
        tree.shell(IMPORTS + "import qs.Services.Keyboard", CLIPBOARD)
        self.assertRecovers(tree)


if __name__ == "__main__":
    main()
