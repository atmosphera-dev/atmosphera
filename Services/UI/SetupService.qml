pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/WallpaperSelection.js" as WallpaperSelection
import qs.Commons
import qs.Services
import qs.Services.Keyboard
import qs.Services.UI

// Preparation belongs to the captured queue operation, not a wizard instance.
// Settings still owns retention/persistence and BindingsService owns Retry/FIFO.
// Whoever leaves the setup goes at once; what is left of it is finished here.
Singleton {
  id: root

  // Requests whose settings were saved while they still waited. That says nothing
  // about their wallpaper.
  property var _savedAhead: ({})
  property int _serial: 0
  // The shortcut requests of skipped setups that can still fail, by their id
  property var _skipped: ({})

  // Setup may only suggest a wallpaper while no output has one.
  function suggestionAllowed() {
    const wallpaper = Settings.data.wallpaper;
    return WallpaperService.isInitialized && !WallpaperSelection.wallpaperChosen(WallpaperService.wallpaperSnapshot(), wallpaper.useSolidColor, WallpaperService.perWorkspace);
  }

  function prepareCapturedSetup(work, complete, requestId) {
    // Only a wallpaper the user picked can hold up the shared queue.
    root._applyWallpaper(work, function (error) {
      if (error && !work.automaticWallpaper) {
        complete({
                   status: "failed",
                   error: error
                 });
        return;
      }
      if (error)
        Logger.w("SetupService", "Setup goes on without the suggested wallpaper:", error.code, error.reason || "");
      if (root._savedAhead[requestId])
        complete({
                   status: "saved"
                 });
      else
        root._save(work, complete, requestId);
    });
  }

  // Saves the choices of a request that is held up, so that they don't wait with it.
  function saveAhead(work, requestId) {
    if (root._savedAhead[requestId])
      return;
    root._saveNow(work, function (saved) {
      if (saved)
        root._savedAhead[requestId] = true;
    });
  }

  // Ends the setup whatever state it is in. Its choices are saved and the style is
  // applied; if that fails, it is kept for the next start of the shell.
  // requestId: what the wizard has asked BindingsService for and given up, or "".
  function skip(work, environment, requestId) {
    const given = requestId ? BindingsService.requestStatus(requestId) : null;
    if (!given?.setupSaved && !root._savedAhead[requestId])
      root._saveNow(given?.attemptId ? Object.assign({}, work, {
                                                       wallpaper: ""
                                                     }) : work, null);
    if (given) {
      root._keepForLater(requestId, given.error || BindingsService.lastError);
      return;
    }
    const id = BindingsService.requestEnvironment(environment, function (success, error, ended) {
      if (success)
        delete root._skipped[ended];
      else
        root._keepForLater(ended, error);
    }, {
      quiet: true
    });
    const asked = BindingsService.requestStatus(id);
    if (asked.outstanding) {
      root._skipped[id] = true;
      // Nobody waits for it here, so the style is kept whatever it waits for.
      if (asked.status === "Waiting")
        BindingsService.storeChoice(environment);
      root._checkSkipped();
    }
  }

  // Their shortcuts can also be held up by a request of somebody else that fails.
  function _checkSkipped() {
    if (BindingsService.state !== "Stopped")
      return;
    const error = BindingsService.lastError;
    for (const id of Object.keys(root._skipped)) {
      // Giving one up can end another one.
      if (root._skipped[id] && BindingsService.requestStatus(id).status === "Waiting")
        root._keepForLater(id, error);
    }
  }

  function _keepForLater(requestId, error) {
    const stage = BindingsService.status.stage;
    delete root._skipped[requestId];
    BindingsService.withdraw(requestId);
    BindingsService.keepChoice(requestId, (stored, problem) => root._reportKept(stored, stored ? stage : "save", stored ? error : problem));
  }

  function _reportKept(stored, stage, error) {
    const place = [I18n.tr("common.settings"), I18n.tr("common.general"), I18n.tr("panels.general.tab-shortcuts")].join(" > ");
    const lines = [error ? BindingsService.reasonText(stage, error) : "", stored ? I18n.tr("toast.bindings.kept", {
                                                                                             place: place
                                                                                           }) : ""];
    ToastService.showWarning(I18n.tr(stored ? "toast.bindings.not-applied" : "bindings.status.setup-failed"), lines.filter(line => line).join("\n"), 10000);
  }

  function _applyWallpaper(work, settled) {
    let done = false;
    function settle(error) {
      if (done)
        return;
      done = true;
      settled(error);
    }
    try {
      if (work.wallpaperDirectory !== Settings.data.wallpaper.directory) {
        Settings.data.wallpaper.directory = work.wallpaperDirectory;
      }
      // The request can run much later, when a wallpaper has been chosen elsewhere.
      if (!work.wallpaper || (work.automaticWallpaper && !root.suggestionAllowed())) {
        settle(null);
        return;
      }
      WallpaperLibrary.apply(WallpaperLibrary.entry(work.wallpaper), {
                               restoreFavoriteTheme: false,
                               onSettled: outcome => settle(WallpaperSelection.setupError(outcome))
                             });
    } catch (error) {
      settle({
               code: "setup-save"
             });
    }
  }

  function _save(work, complete, requestId) {
    try {
      Settings.saveSetupWork(work, function (result) {
        if (result.status === "saved" || result.status === "nothing_to_save")
          Version.markChangelogSeen(Version.currentVersion);
        complete(result);
      }, requestId);
    } catch (error) {
      complete({
                 status: "failed",
                 error: {
                   code: "setup-save"
                 }
               });
    }
  }

  // Outside of the queue, and without waiting for the wallpaper
  function _saveNow(work, complete) {
    const id = "setup-" + (++root._serial);
    root._applyWallpaper(work, function (error) {
      if (error)
        Logger.w("SetupService", "The wallpaper of the setup was not applied:", error.code, error.reason || "");
    });
    root._save(work, function (result) {
      const saved = result.status !== "failed";
      if (saved)
        Settings.releaseManagedRequest(id);
      else {
        Logger.e("SetupService", "The choices of the setup were not saved yet:", result.error?.code);
        // They are saved with the next setting that is.
        Settings.withdrawManagedRequest(id);
      }
      complete?.(saved);
    }, id);
  }

  Connections {
    target: BindingsService
    function onStateChanged() {
      root._checkSkipped();
    }
  }
}
