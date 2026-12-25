#!/usr/bin/env python3
"""Guest-only: the launchers and the wallpaper carousel on small and large outputs.

The real surfaces are measured on an output of their own, also after it changes size.
"""
import json
import os
import shutil
import signal
import subprocess
import time

from qml_probe import bootstrap_fixture
from qml_tree import ERRORS, REPORT, TreeTest, main
from sway_output import SwayOutput

LARGE = (1920, 1080)

UNITS = r'''
  Component.onCompleted: {
    const after = total => Viewport.gapBeside(false, 100, 500, 400, 10, total);
    const before = start => Viewport.gapBeside(true, start, 500, 400, 10, 2000);
    check("the wanted gap, what is left of it, and no room", [after(1010), after(1003), after(1000), after(999)], [10, 3, 0, -1]);
    check("the same before a body", [before(410), before(403), before(399)], [10, 3, -1]);
    check("an unknown output limits nothing", after(0), 10);
    check("a straight tile", Carousel.tileFootprint(300, 400, 1.5, 0), {width: 450, height: 600});
    check("a slanted one reaches farther to one side", Carousel.tileFootprint(300, 400, 1, -0.5), {width: 700, height: 400});
    finish();
  }
'''

# Rectangles of the output, for the fixtures.
MEASURE = r'''
  function collect(item, test, found) {
    if (test(item))
      found.push(item);
    for (const child of item.children || [])
      collect(child, test, found);
    return found;
  }
  function top(item) {
    while (item.parent)
      item = item.parent;
    return item;
  }
  // The smallest upright rectangle around an item, however it is scaled or slanted.
  function bounds(item) {
    const corners = [[0, 0], [item.width, 0], [0, item.height], [item.width, item.height]].map(([x, y]) => item.mapToItem(null, x, y));
    const [left, right] = [Math.min, Math.max].map(pick => pick(...corners.map(corner => corner.x)));
    const [up, down] = [Math.min, Math.max].map(pick => pick(...corners.map(corner => corner.y)));
    return [left, up, right - left, down - up].map(value => Math.round(value * 100) / 100);
  }
'''

LAUNCHER = r'''import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Modules.Panels.Launcher
import qs.Services.UI

ShellRoot {
  id: root
  readonly property var modelData: Quickshell.screens[0] ?? null
  readonly property bool overlay: Quickshell.env("LAUNCHER") === "overlay"
  readonly property var core: overlay ? PanelService.overlayLauncherCore : launcher.launcherCoreRef
''' + MEASURE + r'''
  QtObject {
    id: provider
    property var launcher: null
    property bool hasPreview: true
    property string previewComponentPath: Quickshell.shellDir + "/Preview.qml"
    property string supportedLayouts: "list"
    function handleCommand(query) { return query.startsWith(">test"); }
    function getResults() { return ["a", "b"].map(id => ({id: id, name: id, provider: provider, isImage: false})); }
    function getPreviewData(item) { return item; }
  }
  LauncherOverlayWindow {}
  PanelWindow {
    id: host
    screen: root.modelData
    visible: !root.overlay
    color: "transparent"
    WlrLayershell.exclusionMode: ExclusionMode.Ignore
    anchors { top: true; bottom: true; left: true; right: true }
    Launcher {
      id: launcher
      objectName: "launcherPanel-" + root.modelData?.name
      screen: root.modelData
    }
  }
  IpcHandler {
    target: "fixture"
    function open(): void {
      Settings.data.general.animationDisabled = true;
      Settings.data.appLauncher.overviewLayer = root.overlay;
      Settings.data.appLauncher.enableClipPreview = true;
      Qt.callLater(() => PanelService.openLauncher(root.modelData));
    }
    function place(position: string, bar: string): void {
      Settings.data.appLauncher.position = position;
      Settings.data.bar.position = bar;
    }
    function close(): void { PanelService.closeOverlayLauncher(); }
    function search(): void {
      root.core.providers = [provider];
      root.core.openReady = true;
      root.core.searchText = ">test";
    }
    function state(): string {
      if (!root.core)
        return JSON.stringify({body: null});
      const scene = root.top(root.core);
      const preview = root.collect(scene, item => item.selection !== undefined && item._loadedPath !== undefined, [])[0];
      return JSON.stringify({
        body: root.bounds(root.core),
        preview: preview.visible ? root.bounds(preview) : null,
        loaded: !!preview.item,
        selected: root.core.selection?.item?.id ?? null,
        window: [scene.width, scene.height],
        bar: [Settings.data.bar.position, Style.getBarHeightForScreen(root.modelData.name)]
      });
    }
  }
}
'''

CAROUSEL = r'''import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.Wallpaper
import qs.Services.UI

ShellRoot {
  id: root
  readonly property var cfg: Settings.data.wallpaper.carousel
''' + MEASURE + r'''
  WallpaperCarousel { id: carousel }
  IpcHandler {
    target: "fixture"
    function open(mode: string): void {
      ImageCacheService.init();
      Settings.data.wallpaper.directory = Quickshell.env("TREE") + "/pictures";
      root.cfg.carouselMode = mode;
      WallpaperService.init();
      carousel.open();
    }
    function configure(fields: string): void { Object.assign(root.cfg, JSON.parse(fields)); }
    function next(): void { carousel.cycle(1); }
    function state(): string {
      const view = carousel._currentView;
      const tile = view.currentItem;
      if (!tile)
        return JSON.stringify({tile: null});
      const sizes = view.parent;
      // The slanted card, after the tile's mouse area.
      const card = tile.children[1];
      const held = sizes.heldIndex === tile.index;
      const width = held ? (sizes.heldWidth ?? sizes.width * sizes.holdExpandRatio) : sizes.itemWidth * (sizes.expandSelected ? sizes.expandMultiplier : 1);
      return JSON.stringify({
        tile: root.bounds(card),
        size: [sizes.itemWidth, sizes.itemHeight],
        saved: [root.cfg.itemWidth, root.cfg.itemHeight],
        held: held,
        settled: Math.abs(card.scale - sizes.selectedScale) < 0.0001 && Math.abs(card.width - width) < 0.01,
        window: [sizes.width, sizes.height]
      });
    }
  }
}
'''


def inside(rectangle, window):
    x, y, width, height = rectangle
    return width > 0 and height > 0 and x >= -.5 and y >= -.5 and x + width <= window[0] + .5 and y + height <= window[1] + .5


def clear_of_bar(rectangle, state):
    x, y, width, height = rectangle
    edge, thickness = state["bar"]
    return {"left": x >= thickness, "top": y >= thickness, "right": x + width <= state["window"][0] - thickness,
            "bottom": y + height <= state["window"][1] - thickness}[edge]


class SmallScreensTest(TreeTest):
    def started(self, fixture, size=LARGE, **extra):
        self.shell = tree = self.tree()
        tree.product_shell()
        tree.write("Preview.qml", "import QtQuick\nItem { property var currentItem: null }\n")
        tree.write("shell.qml", bootstrap_fixture(fixture))
        pictures = tree.root / "pictures"
        pictures.mkdir()
        for name in "abc":
            shutil.copyfile(self.source / "Assets/Talia/TaliaBlank.png", pictures / f"{name}.png")
        self.output = SwayOutput(tree, *size)
        self.addCleanup(self.output.stop)
        self.env = tree.environment(**extra) | self.output.environment()
        self.log = tree.root / "shell.log"
        with self.log.open("w") as log:
            self.process = subprocess.Popen(["dbus-run-session", "--", "timeout", "--kill-after=2", "240", "qs", "--no-color", "-p", str(tree.root)],
                                            env=self.env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        self.addCleanup(self.ended, self.process, self.log)
        self.wait(self.state, "the fixture answers")

    def ended(self, process, path):
        """Nothing outlives the case, and nothing went wrong in its log."""
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=20)
        log = path.read_text(errors="replace")
        self.assertIsNone(ERRORS.search(log), log[-8000:])

    def text(self):
        return self.log.read_text(errors="replace")[-8000:]

    def request(self, function, *arguments):
        return subprocess.run(["qs", "-p", str(self.shell.root), "ipc", "call", "fixture", function, *arguments],
                              env=self.env, capture_output=True, text=True, timeout=20)

    def call(self, function, *arguments):
        result = self.request(function, *arguments)
        self.assertEqual(result.returncode, 0, f"{function}: {result.stdout}{result.stderr}\n{self.text()}")
        return result.stdout

    def state(self):
        """None while the fixture is still loading: `qs ipc call` then only prints why."""
        answer = self.request("state").stdout
        return json.loads(answer) if answer.startswith("{") else None

    def wait(self, observe, what):
        # The limit only ends a run that will never get there.
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            value = observe()
            if value:
                return value
            self.assertIsNone(self.process.poll(), f"the shell ended before: {what}\n{self.text()}")
            time.sleep(.05)
        self.fail(f"never seen: {what}\n{self.request('state').stdout}\n{self.text()}")

    def settled(self, ready, what):
        """The first state that is ready and doesn't change any more."""
        last = [None]

        def observe():
            state = self.state()
            same, last[0] = state == last[0], state
            return state if state and same and ready(state) else None
        return self.wait(observe, what)

    def test_rules(self):
        tree = self.tree()
        tree.product("Helpers")
        tree.shell('import "Helpers/ViewportGeometry.js" as Viewport\nimport "Helpers/WallpaperCarouselModel.js" as Carousel', UNITS)
        self.assertShellPasses(tree)

    def launcher(self, kind):
        self.started(LAUNCHER, LAUNCHER=kind)
        self.opened()
        return self.launcher_on(LARGE)

    def opened(self):
        self.call("open")
        self.wait(lambda: self.state()["body"], "the launcher")
        self.call("search")

    def launcher_on(self, size):
        self.output.resize(*size)
        return self.settled(lambda state: state["window"] == list(size) and state["selected"] and state["body"][2] > 0, f"the launcher on {size}")

    def check_launcher(self, kind):
        large = self.launcher(kind)
        self.assertEqual((large["body"][3], large["preview"][2:]), (600, [400, 400]), "both have their full size")
        self.assertTrue(inside(large["body"], LARGE) and inside(large["preview"], LARGE), large)
        self.assertTrue(large["loaded"])

        # A common laptop has room for both.
        laptop = self.launcher_on((1366, 768))
        self.assertEqual((laptop["body"][3], laptop["preview"][2:]), (600, [400, 400]))
        self.assertTrue(inside(laptop["body"], (1366, 768)) and inside(laptop["preview"], (1366, 768)), laptop)

        for size in ((640, 480), (720, 1280)):
            small = self.launcher_on(size)
            self.assertTrue(inside(small["body"], size), small)
            self.assertEqual((small["preview"], small["loaded"]), (None, False), "no room beside the launcher")

        low = self.launcher_on((1600, 420))
        self.assertTrue(inside(low["body"], (1600, 420)), low)
        self.assertTrue(low["preview"] and inside(low["preview"], (1600, 420)), low)
        again = self.launcher_on(LARGE)
        self.assertTrue(inside(again["preview"], LARGE), again)
        # The preview's height on screen follows the selected row, not the output.
        for state in (large, again):
            del state["preview"][1]
        self.assertEqual(again, large, "all of it comes back with the room")

    def test_launcher_panel(self):
        self.check_launcher("panel")

    def test_launcher_above_windows(self):
        self.check_launcher("overlay")

    def test_launcher_above_windows_keeps_clear_of_the_bar(self):
        self.launcher("overlay")
        self.launcher_on((640, 480))
        for bar in ("left", "right", "top", "bottom"):
            for position in ("center", "follow_bar", "top_left", "bottom_right"):
                with self.subTest(bar=bar, position=position):
                    self.call("close")
                    self.wait(lambda: not self.state()["body"], "the launcher closes")
                    self.call("place", position, bar)
                    self.opened()
                    state = self.launcher_on((640, 480))
                    self.assertEqual(state["bar"][0], bar)
                    self.assertTrue(inside(state["body"], (640, 480)), state)
                    # One in the opposite corner may lie on a bar it isn't placed by.
                    if position in ("center", "follow_bar"):
                        self.assertTrue(clear_of_bar(state["body"], state), state)

    def carousel(self, mode):
        self.started(CAROUSEL)
        self.call("open", mode)
        return self.carousel_on(LARGE)

    def carousel_on(self, size, held=False):
        self.output.resize(*size)
        return self.settled(lambda state: state["tile"] and state["window"] == list(size) and state["settled"] and state["held"] == held,
                            f"the selected wallpaper on {size}")

    def test_carousel(self):
        for mode in ("wrap", "infinite"):
            with self.subTest(mode=mode):
                large = self.carousel(mode)
                self.assertEqual(large["size"], [300, 420])
                self.assertTrue(inside(large["tile"], LARGE), large)
                for size in ((640, 400), (480, 854)):
                    small = self.carousel_on(size)
                    self.assertTrue(inside(small["tile"], size), small)
                    self.assertEqual(small["saved"], [300, 420], "the saved size stays")
                    self.assertAlmostEqual(small["size"][0] / small["size"][1], 300 / 420, delta=.01)
                self.call("configure", '{"expandSelected": "true", "expandMultiplier": 200}')
                wide = self.carousel_on((640, 480))
                self.assertTrue(inside(wide["tile"], (640, 480)), wide)
                self.call("configure", '{"expandSelected": "false"}')
                self.assertEqual(self.carousel_on(LARGE), large, "the full size comes back with the room")

    def test_held_wallpaper(self):
        self.carousel("wrap")
        self.call("configure", '{"enableHoldExpand": "true", "holdDelay": 1, "holdExpandRatio": 90}')
        self.output.resize(800, 600)
        self.call("next")
        state = self.carousel_on((800, 600), held=True)
        self.assertTrue(inside(state["tile"], (800, 600)), state)


if __name__ == "__main__":
    main()
