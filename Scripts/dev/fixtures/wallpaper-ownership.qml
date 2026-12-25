import QtQuick
import Quickshell
import qs.Commons
import qs.Services.UI

// Drives the real wallpaper owner. The runner supplies folders "one" and "two"
// with one image each, and a script that edits the saved settings from outside.
ShellRoot {
  id: root
  readonly property string inputs: Quickshell.env("WALLPAPER_INPUTS")
  readonly property string output: Quickshell.screens[0]?.name ?? ""
  readonly property var service: WallpaperService
  readonly property string shown: "/fixture/shown.png"
  readonly property string elsewhere: "/fixture/elsewhere.png"
  property var results: ({})
  property var events: []
  property var waiting: null

  SettingsBootstrap {}

  function record(name: string, ok: bool): void {
    results[name] = ok;
  }

  function folder(name: string): var {
    return [
          {
            name: output,
            directory: inputs + "/" + name
          }
        ];
  }

  function listed(name: string): bool {
    return !WallpaperLibrary.scanning && JSON.stringify(WallpaperLibrary.paths(output)) === JSON.stringify([inputs + "/" + name + "/image.png"]);
  }

  function waitFor(ready: var, next: var): void {
    waiting = {
      ready,
      next
    };
  }

  function scheme(path: string): string {
    return WallpaperService.favoriteEntryForPath(path).colorScheme;
  }

  function resetFavorites(): void {
    Settings.data.wallpaper.favorites = [shown, elsewhere].map(path => ({
      path,
      appearance: "dark",
      colorScheme: "Saved"
    }));
    service.currentWallpapers = {
      [output]: {
        light: shown,
        dark: shown
      },
      "OTHER-1": {
        light: elsewhere,
        dark: elsewhere
      }
    };
  }

  function start(): void {
    Settings.data.colorSchemes.monitorForColors = output;
    resetFavorites();
    service._saveOutgoingFavorites("/fixture/new.png", "OTHER-1", "dark");
    record("secondary output keeps the saved theme", scheme(elsewhere) === "Saved");
    service._saveOutgoingFavorites("/fixture/new.png", output, "dark");
    record("color output saves its theme", scheme(shown) === Settings.data.colorSchemes.predefinedScheme);
    resetFavorites();
    WallpaperService.scheduleFavoriteSchemeSnapshot(shown, "dark");
    snapshotTaken.next = replacedBeforeSnapshot;
    snapshotTaken.start();
  }

  function replacedBeforeSnapshot(): void {
    record("a shown favorite follows its theme", scheme(shown) === Settings.data.colorSchemes.predefinedScheme);
    resetFavorites();
    WallpaperService.scheduleFavoriteSchemeSnapshot(shown, "dark");
    service.currentWallpapers = {
      [output]: {
        light: "/fixture/new.png",
        dark: "/fixture/new.png"
      }
    };
    snapshotTaken.next = checkFolders;
    snapshotTaken.start();
  }

  function checkFolders(): void {
    record("a replaced favorite keeps its theme", scheme(shown) === "Saved");
    Settings.data.wallpaper.enableMultiMonitorDirectories = true;
    Settings.data.wallpaper.monitorDirectories = folder("one");
    waitFor(() => listed("one"), editOutside);
  }

  function editOutside(): void {
    record("a local edit lists the folder", true);
    events = [];
    Quickshell.execDetached(["python3", Quickshell.env("WALLPAPER_EDIT"), inputs + "/one", inputs + "/two"]);
    waitFor(() => listed("two"), checkOutside);
  }

  function checkOutside(): void {
    record("an outside edit drops the old rows first", JSON.stringify(events) === JSON.stringify([[output, inputs + "/two", 0]]));
    events = [];
    Settings.data.wallpaper.monitorDirectories = [
          {
            name: "OTHER-1",
            directory: "/elsewhere"
          }
        ].concat(folder("two"));
    record("an unrelated edit does not rescan", !WallpaperLibrary.scanning && events.length === 0 && listed("two"));
    Settings.data.wallpaper.monitorDirectories = folder("one");
    Settings.data.wallpaper.monitorDirectories = folder("two");
    waitFor(() => !WallpaperLibrary.scanning, finish);
  }

  function finish(): void {
    record("the newest folder wins", listed("two"));
    console.log("WALLPAPER_OWNERSHIP|" + JSON.stringify(results) + "|END");
    Qt.exit(0);
  }

  Connections {
    target: WallpaperService
    function onWallpaperDirectoryChanged(screenName, directory) {
      root.events.push([screenName, directory, WallpaperLibrary.paths(screenName).length]);
    }
  }

  // The owner takes its snapshot after its own 450 ms debounce.
  Timer {
    id: snapshotTaken
    property var next: null
    interval: 900
    onTriggered: next()
  }

  Timer {
    interval: 50
    running: true
    repeat: true
    onTriggered: {
      if (!root.waiting || !root.waiting.ready())
        return;
      const next = root.waiting.next;
      root.waiting = null;
      next();
    }
  }

  Timer {
    interval: 20000
    running: true
    onTriggered: {
      console.log("WALLPAPER_OWNERSHIP|" + JSON.stringify(Object.assign({
                                                                          "reached the end": false
                                                                        }, root.results)) + "|END");
      Qt.exit(2);
    }
  }

  Timer {
    interval: 0
    running: Settings.isLoaded && root.output !== ""
    onTriggered: root.start()
  }
}
