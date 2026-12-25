pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/WallpaperSelection.js" as WallpaperSelection
import qs.Commons
import qs.Services
import qs.Services.UI

// Preparation belongs to the captured queue operation, not a wizard instance.
// Settings still owns retention/persistence and BindingsService owns Retry/FIFO.
Singleton {
  id: root

  // Setup may only suggest a wallpaper while no output has one.
  function suggestionAllowed() {
    const wallpaper = Settings.data.wallpaper;
    return WallpaperService.isInitialized && !WallpaperSelection.wallpaperChosen(WallpaperService.wallpaperSnapshot(), wallpaper.useSolidColor, WallpaperService.perWorkspace);
  }

  function prepareCapturedSetup(work, complete, requestId) {
    var finished = false;
    var wallpaperSettled = false;
    function finish(result) {
      if (finished)
        return;
      finished = true;
      complete(result);
    }
    function save() {
      try {
        Settings.saveSetupWork(work, function (result) {
          if (result.status === "saved" || result.status === "nothing_to_save")
            Version.markChangelogSeen(Version.currentVersion);
          finish(result);
        }, requestId);
      } catch (error) {
        finish({
                 status: "failed",
                 error: {
                   code: "setup-save"
                 }
               });
      }
    }
    // Only a wallpaper the user picked can hold up the shared queue.
    function settleWallpaper(error) {
      if (wallpaperSettled)
        return;
      wallpaperSettled = true;
      if (!error || work.automaticWallpaper) {
        if (error)
          Logger.w("SetupService", "Setup goes on without the suggested wallpaper:", error.code, error.reason || "");
        save();
      } else {
        finish({
                 status: "failed",
                 error: error
               });
      }
    }
    try {
      if (work.wallpaperDirectory !== Settings.data.wallpaper.directory) {
        Settings.data.wallpaper.directory = work.wallpaperDirectory;
      }
      // The request can run much later, when a wallpaper has been chosen elsewhere.
      if (!work.wallpaper || (work.automaticWallpaper && !root.suggestionAllowed())) {
        settleWallpaper(null);
        return;
      }
      WallpaperLibrary.apply(WallpaperLibrary.entry(work.wallpaper), {
                               restoreFavoriteTheme: false,
                               onSettled: outcome => settleWallpaper(WallpaperSelection.setupError(outcome))
                             });
    } catch (error) {
      settleWallpaper({
                        code: "setup-save"
                      });
    }
  }
}
