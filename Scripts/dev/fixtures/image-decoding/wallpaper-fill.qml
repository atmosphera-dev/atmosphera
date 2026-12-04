import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Background
import qs.Services.UI

ShellRoot {
  id: root

  readonly property string inputs: Quickshell.env("IMAGE_FIXTURES")
  readonly property string output: Quickshell.env("IMAGE_OUTPUT")
  readonly property string monitor: Quickshell.screens[0]?.name ?? ""
  readonly property var modes: ["crop", "fit", "stretch", "center", "repeat", "tiny-repeat"]
  readonly property var qtModes: [Image.PreserveAspectCrop, Image.PreserveAspectFit, Image.Stretch, Image.Pad, Image.Tile]
  property int index: 0
  property int frame: 0
  property string requestedPath: ""
  property bool admitted: false

  Background {
    id: background
  }

  Component.onCompleted: {
    ImageCacheService.init();
    WallpaperService.init();
  }

  Timer {
    interval: 40
    repeat: true
    running: !root.requestedPath
    onTriggered: {
      if (!Settings.isLoaded || !WallpaperService.isInitialized || !ImageCacheService.initialized || !root.monitor)
        return;
      Settings.data.wallpaper.fillColor = "#17395b";
      Settings.data.wallpaper.transitionType = ["none"];
      Settings.data.wallpaper.skipStartupTransition = true;
      Settings.data.wallpaper.useOriginalImages = true;
      Settings.data.wallpaper.fillMode = root.modes[root.index];
      root.requestedPath = root.inputs + "/fill.png";
      WallpaperService.changeWallpaper(root.requestedPath, root.monitor, "auto", (ok, screens) => {
        root.admitted = ok && screens.includes(root.monitor);
        if (!root.admitted)
          Qt.exit(2);
      });
    }
  }

  function grab(cachedPath, changing) {
    const mode = modes[index];
    const window = background.instances[0].item;
    const visual = window.contentItem.children.filter(child => child.visible && child.width > 0 && child.height > 0).pop();
    const settled = !changing || (window.currentWallpaper.status === Image.Ready && window.currentWallpaper.fillMode === qtModes[index]);
    if (!cachedPath || window.transitioning || !visual?.grabToImage(result => {
      if (changing && !result.saveToFile(root.output + "/handoff-" + mode + "-" + root.frame++ + ".png")) {
        Qt.exit(3);
        return;
      }
      if (!settled) {
        Qt.callLater(root.grab, cachedPath, true);
        return;
      }
      if (!result.saveToFile(root.output + "/" + mode + ".png")) {
        Qt.exit(3);
        return;
      }
      console.log("WALLPAPER_FILL|" + mode + "|" + window.width + "x" + window.height);
      if (++root.index === root.modes.length) {
        Qt.quit();
      } else if (root.index === root.modes.length - 1) {
        root.requestedPath = root.inputs + "/tiny.png";
        WallpaperService.changeWallpaper(root.requestedPath, root.monitor, "auto", (ok, screens) => {
          root.admitted = ok && screens.includes(root.monitor);
          if (!root.admitted)
            Qt.exit(2);
        });
      } else {
        root.frame = 0;
        Settings.data.wallpaper.fillMode = root.modes[root.index];
        Qt.callLater(root.grab, cachedPath, true);
      }
    }))
      Qt.exit(4);
  }

  Connections {
    target: WallpaperService
    function onWallpaperProcessingComplete(screenName, path, cachedPath) {
      if (root.admitted && screenName === root.monitor && path === root.requestedPath)
        root.grab(cachedPath, false);
    }
  }

  Timer {
    interval: 15000
    running: true
    onTriggered: Qt.exit(5)
  }
}
