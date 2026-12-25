#!/usr/bin/env python3
"""Guest-only: a new overview starts with the picture the desktop shows, or with none."""
import shutil

from qml_probe import bootstrap_fixture
from qml_tree import REPORT, TreeTest, main

FIXTURE = r'''import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Background as Desktop
import qs.Services.UI

ShellRoot {
  id: root
''' + REPORT + r'''
  readonly property string monitor: Quickshell.screens[0].name
  readonly property var desktop: background.item?.instances[0]?.item ?? null
  readonly property var overviewWindow: overview.item?.item?.instances[0] ?? null
  function path(name) { return Quickshell.env("TREE") + "/pictures/" + name; }
  function request(name) { WallpaperService.wallpaperChanged(monitor, path(name)); }
  function shown() { return desktop?._displayedPath.split("/").pop() ?? null; }
  function recorded() { return WallpaperService.presentedWallpaper(monitor)?.path.split("/").pop() ?? null; }
  // What an overview shows that opens now, and whether it shows anything.
  function opened() {
    overview.active = false;
    overview.active = true;
    return [overviewWindow.wallpaper.split("/").pop(), overviewWindow.preprocessedWallpaper !== "", overviewWindow.visible];
  }
  // Each step waits for its condition, then acts.
  property var steps: [
    [() => WallpaperService.isInitialized && ImageCacheService.initialized && desktop, () => {}],
    // The background has asked for its own first picture by now.
    [() => true, () => request("a.png")],
    [() => shown() === "a.png" && recorded() === "a.png", () => {
      check("the picture that was announced", opened(), ["a.png", true, true]);
      Settings.data.wallpaper.transitionType = ["fade"];
      request("b.png");
    }],
    // Its fade takes a minute, so it is still running when the next request comes.
    [() => desktop.transitioning, () => request("missing.png")],
    [() => !desktop.transitioning && desktop.errorReason !== "", () => {
      check("the picture whose fade was interrupted stays", shown(), "b.png");
      check("and a new overview shows it", opened(), ["b.png", true, true]);
      background.active = false;
    }],
    [() => !background.item, () => {
      check("nothing is known once the background is gone", recorded(), null);
      check("so a new overview waits", opened(), ["", false, false]);
      Settings.data.wallpaper.transitionType = ["none"];
      background.active = true;
    }],
    [() => desktop, () => request("a.png")],
    [() => overviewWindow.wallpaper !== "", () => {
      check("the open overview follows the new background", [overviewWindow.wallpaper, shown(), recorded()], [path("a.png"), "a.png", "a.png"]);
      finish();
    }]
  ]
  Loader {
    id: background
    sourceComponent: Desktop.Background {}
  }
  Loader {
    id: overview
    active: false
    sourceComponent: Desktop.Overview { active: true }
  }
  Component.onCompleted: {
    ImageCacheService.init();
    WallpaperService.init();
    Settings.data.wallpaper.useSolidColor = false;
    Settings.data.wallpaper.transitionType = ["none"];
    Settings.data.wallpaper.transitionDuration = 60000;
    Settings.data.wallpaper.skipStartupTransition = true;
    Settings.data.wallpaper.overviewBlur = 0;
  }
  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      if (!root.steps[0][0]())
        return;
      const act = root.steps.shift()[1];
      if (root.steps.length === 0)
        stop();
      act();
    }
  }
}
'''


class OverviewWallpaperTest(TreeTest):
    def test_new_overview(self):
        tree = self.tree()
        tree.product_shell()
        pictures = tree.root / "pictures"
        pictures.mkdir()
        for name in ("a.png", "b.png"):
            shutil.copyfile(self.source / "Assets/Talia/TaliaBlank.png", pictures / name)
        tree.write("shell.qml", bootstrap_fixture(FIXTURE))
        self.assertShellPasses(tree, seconds=90, session=True, QT_QUICK_BACKEND="software")


if __name__ == "__main__":
    main()
