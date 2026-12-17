pragma Singleton

import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Compositor
import qs.Services.Keyboard

// Atmosphera session init seam — runs on every shell start.
// Compositor configuration and graphical helpers have separate lifetimes.
Singleton {
  id: root

  property bool _initialized: false

  function init(onComplete) {
    if (_initialized) {
      if (typeof onComplete === "function")
        BindingsService.observeStartup(onComplete);
      return;
    }
    _initialized = true;
    Logger.d("InitService", "Session init");
    NiriSnippetsService.init();
    SessionHelpers.init();
    // Install ownership/hold before any existing startup side effect. The
    // owner retains this initialization operation if any stage fails.
    BindingsService.init(function (environment, complete) {
      KeydService.init(environment, function (keydOk, keydError) {
        if (!keydOk) {
          complete(false, keydError);
          return;
        }
        var compositorResult = null;
        var xremapResult = null;
        function settle() {
          if (compositorResult && xremapResult)
            complete(compositorResult.ok && xremapResult.ok, compositorResult.error || xremapResult.error);
        }
        CompositorInit.init(environment, function (ok, error) {
          compositorResult = {
            "ok": ok,
            "error": error
          };
          settle();
        });
        XremapService.init(environment, function (ok, error) {
          xremapResult = {
            "ok": ok,
            "error": error
          };
          settle();
        });
      });
    }, onComplete);
  }
}
