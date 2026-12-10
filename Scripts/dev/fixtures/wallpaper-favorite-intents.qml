import QtQuick
import Quickshell
import qs.Commons
import qs.Services.UI

ShellRoot {
  id: root
  // The runner installs a held-admission fixture in its disposable service copy.
  readonly property var heldAdmission: WallpaperService
  SettingsBootstrap {}

  function run() {
    const path = "/fixture/pending.png";
    const existing = "/fixture/existing.png";
    const other = "/fixture/other.png";
    Settings.data.wallpaper.favorites = [
          {
            path: existing,
            appearance: "light"
          }
        ];
    const removed = WallpaperSources.setFavorite(existing, false, "", false, "light");
    const addAccepted = WallpaperSources.setFavorite(path, true, "Virtual-1", false, "light");
    const removeAccepted = WallpaperSources.setFavorite(path, false, "Virtual-1", false, "light");
    const otherAccepted = WallpaperSources.setFavorite(other, true, "Virtual-1", false, "light");
    heldAdmission.finishFavoriteFixture(path);
    heldAdmission.finishFavoriteFixture(other);
    const results = [removed, addAccepted, removeAccepted, otherAccepted, WallpaperService.favoriteEntryForPath(existing) === null, WallpaperService.favoriteEntryForPath(path) === null, WallpaperService.favoriteEntryForPath(other)?.appearance === "light"];
    console.info("WALLPAPER_INTENTS: " + JSON.stringify(results));
    Qt.exit(results.every(Boolean) ? 0 : 2);
  }

  Timer {
    interval: 0
    running: Settings.isLoaded
    onTriggered: root.run()
  }
}
