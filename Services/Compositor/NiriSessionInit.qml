pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import qs.Services.Compositor

Singleton {
  id: root
  readonly property string xdgConfigHome: Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config"
  readonly property string niriDir: root.xdgConfigHome + "/niri"
  readonly property string sessionConfig: root.niriDir + "/atmosphera-session.kdl"
  readonly property string baselineSource: Quickshell.shellDir + "/Configs/niri/atmosphera.kdl"
  property bool _busy: false
  // Set by InputMethodBinds while it retires atmosphera-i18n.kdl: the session is
  // generated without the include first, so niri never reloads a config that
  // includes a file that is about to be removed.
  property bool excludeI18n: false
  property var _pendingLoader: null
  readonly property var _bridge: ipcLoader.status === Loader.Ready ? ipcLoader.item : null

  function init(environment, complete) {
    root.regenerate(environment, complete);
  }

  function regenerate(environment, complete) {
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
    var terminal = false;
    function finish(success, error) {
      if (terminal)
        return;
      terminal = true;
      root._busy = false;
      root._pendingLoader = null;
      if (typeof complete === "function")
        complete(success, error || "", true);
    }
    ipcLoader.active = true;
    if (ipcLoader.status === Loader.Error || (root._bridge && !root._bridge.stateApiAvailable)) {
      NiriIpcStatus.reportUnavailable();
      finish(false, "niriqml 0.3.0 or newer required for configuration handoff");
      return;
    }
    function handoff() {
      if (root._bridge && root._bridge.stateApiAvailable) {
        root._bridge.activate(root.sessionConfig, finish);
      } else if (ipcLoader.status === Loader.Error || ipcLoader.status === Loader.Ready) {
        NiriIpcStatus.reportUnavailable();
        finish(false, "niriqml 0.3.0 or newer required for configuration handoff");
      } else {
        root._pendingLoader = handoff;
      }
    }
    try {
      const peer = root._bridge && root._bridge.peerPid > 0 ? String(root._bridge.peerPid) : "-1";
      const command = ["python3", "-B", Quickshell.shellDir + "/Scripts/python/src/niri/session-config.py", "--directory", root.niriDir, "--baseline", root.baselineSource, "--peer-pid", peer, "--environment", environment];
      if (root.excludeI18n)
        command.push("--exclude-i18n");
      OwnedProcess.run(root, command, null, function (generated) {
        if (!generated.success) {
          finish(false, generated.stderr.trim() || "Niri session generation failed: " + generated.error);
          return;
        }
        handoff();
      });
    } catch (error) {
      finish(false, "Session preparation failed");
    }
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
