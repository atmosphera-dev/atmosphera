pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/CompositorEnvironment.js" as CompositorEnvironment
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import qs.Commons
import qs.Services.Compositor
import qs.Services.UI

Singleton {
  id: root

  readonly property bool managesFcitx5: Settings.data.inputMethod.launchFcitx5
  readonly property bool supported: NiriIpcStatus.isNiriSession || !!Quickshell.env("HYPRLAND_INSTANCE_SIGNATURE") || CompositorEnvironment.isMangoDesktop(Quickshell.env("XDG_CURRENT_DESKTOP"))
  property string notice: ""
  property bool _initialized: false
  property bool _running: false
  property bool _dirty: false

  function init() {
    if (root._initialized || !root.supported)
      return;
    root._initialized = true;
    root.reconcile();
  }

  function command(action) {
    return ["python3", "-B", Quickshell.shellDir + "/Scripts/python/src/session/session-helpers.py", action, "--profile", JSON.stringify(SettingsPaths.helperProfile)];
  }

  function publishNotice(message) {
    if (message === root.notice)
      return;
    root.notice = message;
    if (message) {
      Logger.w("SessionHelpers", message);
      ToastService.showNotice(I18n.tr("panels.general.input-method-management-title"), message);
    }
  }

  function reconcile() {
    if (!root._initialized)
      return;
    if (root._running) {
      root._dirty = true;
      return;
    }
    root._running = true;
    root._dirty = false;
    const args = root.command(root.managesFcitx5 ? "fcitx-on" : "fcitx-off");
    if (NiriSessionInit.activeConfig !== "")
      args.push("--niri-config", NiriSessionInit.activeConfig);
    OwnedProcess.run(root, args, null, function (result) {
      root._running = false;
      if (root._dirty) {
        root.reconcile();
        return;
      }
      root.publishNotice(result.success ? "" : result.stderr.trim() || result.error);
    });
  }

  onManagesFcitx5Changed: root.reconcile()

  Connections {
    target: NiriSessionInit
    function onConfigAccepted() {
      root.reconcile();
    }
  }
}
