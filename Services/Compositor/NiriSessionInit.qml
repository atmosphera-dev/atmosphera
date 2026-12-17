pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import qs.Commons
import qs.Services.Compositor

Singleton {
  id: root
  readonly property string xdgConfigHome: Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config"
  readonly property string niriDir: root.xdgConfigHome + "/niri"
  readonly property string sessionConfig: root.niriDir + "/atmosphera-session.kdl"
  readonly property string baselineSource: Quickshell.shellDir + "/Configs/niri/atmosphera.kdl"
  readonly property string activeConfig: root._activeConfig
  // A new generation can use exactly the same path as the previous one.
  signal configAccepted
  property string _activeConfig: ""
  property bool _busy: false
  property var _pendingLoader: null
  readonly property var _bridge: ipcLoader.status === Loader.Ready ? ipcLoader.item : null

  function init(environment, complete) {
    root.regenerate(environment, complete);
  }

  function regenerate(environment, complete) {
    root._regenerate(environment, root._savedSnippets(), complete);
  }

  function _savedSnippets() {
    return Settings.data.compositor?.niri?.enabledSnippets ?? [];
  }

  function applySnippets(snippets, complete) {
    const environment = String(Settings.data.bindings.environment || "none");
    root._regenerate(environment, snippets, function (success, error, applicable) {
      complete(applicable && success, applicable ? error : "Niri session is unavailable");
    }, root._savedSnippets());
  }

  function _regenerate(environment, snippets, complete, restoreSnippets) {
    if (!NiriIpcStatus.isNiriSession) {
      if (typeof complete === "function")
        complete(true, "", false);
      return;
    }
    if (root._busy) {
      if (typeof complete === "function")
        complete(false, "Concurrent niri generation rejected", true);
      return;
    }
    root._busy = true;
    root._generate(environment, snippets, false, function (success, error) {
      root._busy = false;
      if (typeof complete === "function")
        complete(success, error, true);
    }, restoreSnippets);
  }

  // Hold the generation slot across the file operation and any rollback.
  // A concurrent bindings request must not republish the include mid-retirement
  // or prevent us from restoring it on failure.
  function retireI18n(environment, remove, complete) {
    if (!NiriIpcStatus.isNiriSession || root._busy) {
      complete("Niri session is unavailable or busy; legacy i18n file left in place");
      return;
    }
    root._busy = true;
    function finish(error) {
      root._busy = false;
      complete(error);
    }
    const snippets = root._savedSnippets();
    root._generate(environment, snippets, true, function (success, error) {
      if (!success) {
        finish("session without the legacy include was not applied: " + error);
        return;
      }
      remove(function (removeError) {
        if (!removeError) {
          finish("");
          return;
        }
        root._generate(environment, snippets, false, function (restored, restoreError) {
          finish(restored ? removeError : removeError + "; could not restore the legacy include: " + restoreError);
        });
      });
    });
  }

  function _generate(environment, snippets, excludeI18n, complete, restoreSnippets) {
    var terminal = false;
    function finish(success, error) {
      if (terminal)
        return;
      terminal = true;
      root._pendingLoader = null;
      if (success) {
        root._activeConfig = root.sessionConfig;
        root.configAccepted();
      }
      complete(success, error || "");
    }
    ipcLoader.active = true;
    if (ipcLoader.status === Loader.Error || (root._bridge && !root._bridge.stateApiAvailable)) {
      NiriIpcStatus.reportUnavailable();
      finish(false, "niriqml 0.3.0 or newer required for configuration handoff");
      return;
    }
    function handoffFinished(success, error) {
      if (success || restoreSnippets === undefined) {
        finish(success, error);
        return;
      }
      // Niri may watch the wrapper even if its action reply was lost. Put
      // the saved selection back before releasing the generation slot.
      publish(restoreSnippets, function (restored) {
        finish(false, restored.success ? error : error + "; could not restore the saved snippets: " + restored.stderr.trim());
      });
    }
    function handoff() {
      if (root._bridge && root._bridge.stateApiAvailable) {
        root._bridge.activate(root.sessionConfig, handoffFinished);
      } else if (ipcLoader.status === Loader.Error || ipcLoader.status === Loader.Ready) {
        NiriIpcStatus.reportUnavailable();
        handoffFinished(false, "niriqml 0.3.0 or newer required for configuration handoff");
      } else {
        root._pendingLoader = handoff;
      }
    }
    function publish(selection, done) {
      try {
        const peer = root._bridge && root._bridge.peerPid > 0 ? String(root._bridge.peerPid) : "-1";
        const command = ["python3", "-B", Quickshell.shellDir + "/Scripts/python/src/niri/session-config.py", "--directory", root.niriDir, "--baseline", root.baselineSource, "--peer-pid", peer, "--environment", environment, "--systemd-route=auto"];
        for (const snippet of selection)
          command.push("--enabled-snippet=" + snippet);
        if (excludeI18n)
          command.push("--exclude-i18n");
        OwnedProcess.run(root, command, null, done);
      } catch (error) {
        finish(false, "Session preparation failed: " + error);
      }
    }
    publish(snippets, function (generated) {
      if (generated.success)
        handoff();
      else
        finish(false, generated.stderr.trim() || "Niri session generation failed: " + generated.error);
    });
  }

  Loader {
    id: ipcLoader
    active: false
    source: "NiriSessionIpc.qml"
    onStatusChanged: {
      if (root._pendingLoader && (status === Loader.Ready || status === Loader.Error)) {
        const ready = root._pendingLoader;
        root._pendingLoader = null;
        ready();
      }
    }
  }
}
