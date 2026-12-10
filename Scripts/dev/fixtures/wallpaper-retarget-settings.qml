import QtQuick
import Quickshell
import qs.Commons

ShellRoot {
  id: root

  readonly property bool restart: Quickshell.env("WALLPAPER_RETARGET_RESTART") === "1"
  readonly property var oldFavorite: ({
                                        path: "/old/pack/second.jpg",
                                        appearance: "dark",
                                        paletteColors: ["#112233", "#445566"]
                                      })
  readonly property var newFavorite: ({
                                        path: "/new/pack/second.jpg",
                                        appearance: "dark",
                                        paletteColors: ["#112233", "#445566"]
                                      })
  property bool started: false

  function checkSettings(favorite, directory) {
    const values = Settings.data.wallpaper;
    const favorites = Settings.store.copyValue(values.favorites);
    return values.directory === directory && values.fillMode === "fit" && favorites.length === 1 && favorites[0].path === favorite.path && favorites[0].appearance === favorite.appearance && JSON.stringify(favorites[0].paletteColors) === JSON.stringify(favorite.paletteColors);
  }

  function finish(error) {
    if (error) {
      console.error("WALLPAPER_RETARGET_SETTINGS_FAIL: " + error);
      Qt.exit(2);
    } else {
      console.log("WALLPAPER_RETARGET_SETTINGS_PASS: " + (restart ? "restart" : "saved"));
      Qt.exit(0);
    }
  }

  function run() {
    if (started || !Settings.isLoaded)
      return;
    started = true;
    if (restart) {
      finish(checkSettings(newFavorite, "/new/pack") ? "" : "restart projection");
      return;
    }
    if (!checkSettings(oldFavorite, "/old/pack")) {
      finish("legacy preimage and user override");
      return;
    }
    if (typeof Settings.saveWallpaperRetarget !== "function") {
      finish("missing owner operation");
      return;
    }
    Settings.saveWallpaperRetarget([[['wallpaper', 'favorites'], [newFavorite]], [['wallpaper', 'directory'], '/new/pack']], function saved(ok) {
      finish(ok && checkSettings(newFavorite, "/new/pack") ? "" : "save receipt and effective publication");
    });
  }

  Connections {
    target: Settings
    function onSettingsLoaded() {
      Qt.callLater(root.run);
    }
  }

  Component.onCompleted: Qt.callLater(root.run)
  Timer {
    interval: 20000
    running: true
    onTriggered: root.finish("no terminal result")
  }
}
