pragma Singleton
import DBus 1.0

import QtQuick
import Quickshell
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import "../../Helpers/PluginSourceIdentity.js" as SourceIdentity
import "../../Helpers" as Helpers
import qs.Commons
import qs.Services.UI

Singleton {
  id: root

  property bool isInhibited: false
  property string reason: I18n.tr("system.user-requested")
  property var activeInhibitors: []
  property var timeout: null // in seconds

  // Whether a native Wayland inhibitor can work: the compositor offers the
  // protocol and at least one window that carries an inhibitor is on screen.
  // Until both are known, systemd-inhibit does the work.
  readonly property bool nativeInhibitorAvailable: inhibitProtocolOffered && _inhibitorSurfaces.length > 0
  property bool inhibitProtocolOffered: false
  property var _inhibitorSurfaces: []
  property bool _protocolChecked: false

  // fdo ScreenSaver channel (capability-detected; niri serves the
  // interface in-process and gates its idle notifier on it). Should the
  // shell ever serve org.freedesktop.ScreenSaver itself, the owner
  // detection here must not self-deal.
  Helpers.BusLease {
    id: screenSaver
    bus: SessionBus
    service: "org.freedesktop.ScreenSaver"
    kind: "screensaver"
    onFailed: error => Logger.w("IdleInhibitor", error)
  }

  function init() {
    Logger.i("IdleInhibitor", "Service started");
    checkInhibitProtocol();
  }

  function checkInhibitProtocol() {
    if (_protocolChecked)
      return;
    _protocolChecked = true;
    const systemDir = SourceIdentity.systemShellDir(Quickshell.shellDir, Quickshell.env("ATMOSPHERA_SYSTEM_SHELL_DIR"));
    OwnedProcess.run(root, ["timeout", "5", "python3", "-B", systemDir + "/Scripts/python/idle-inhibit-protocol.py"], null, function (result) {
      root.inhibitProtocolOffered = result.success;
      if (!result.success)
        Logger.w("IdleInhibitor", "Keep Awake uses systemd-inhibit only:", result.stderr || result.error);
    });
  }

  // Called for every window that carries an inhibitor, when it is shown,
  // hidden or destroyed.
  function setInhibitorSurface(surface, live) {
    const others = _inhibitorSurfaces.filter(known => known !== surface);
    _inhibitorSurfaces = live ? others.concat([surface]) : others;
  }

  // Add an inhibitor
  function addInhibitor(id, reason = "Application request") {
    if (activeInhibitors.includes(id)) {
      Logger.w("IdleInhibitor", "Inhibitor already active:", id);
      return false;
    }

    activeInhibitors.push(id);
    updateInhibition(reason);
    Logger.d("IdleInhibitor", "Added inhibitor:", id);
    return true;
  }

  // Remove an inhibitor
  function removeInhibitor(id) {
    const index = activeInhibitors.indexOf(id);
    if (index === -1) {
      Logger.w("IdleInhibitor", "Inhibitor not found:", id);
      return false;
    }

    activeInhibitors.splice(index, 1);
    updateInhibition();
    Logger.d("IdleInhibitor", "Removed inhibitor:", id);
    return true;
  }

  // Update the actual system inhibition
  function updateInhibition(newReason = reason) {
    const shouldInhibit = activeInhibitors.length > 0;

    if (shouldInhibit === isInhibited) {
      return;
      // No change needed
    }

    if (shouldInhibit) {
      startInhibition(newReason);
    } else {
      stopInhibition();
    }
  }

  // Start system inhibition
  function startInhibition(newReason) {
    reason = newReason;
    isInhibited = true;
    screenSaver.setWanted("/org/freedesktop/ScreenSaver", {
                            key: newReason,
                            reason: newReason
                          });
    reconcileFallback();
    Logger.i("IdleInhibitor", "Started inhibition:", reason);
  }

  // Stop system inhibition
  function stopInhibition() {
    if (!isInhibited)
      return;

    isInhibited = false;
    screenSaver.setWanted("/org/freedesktop/ScreenSaver", null);
    reconcileFallback();
    Logger.i("IdleInhibitor", "Stopped inhibition");
  }

  function reconcileFallback() {
    const command = isInhibited && !nativeInhibitorAvailable ? ["systemd-inhibit", "--what=idle", "--why=" + reason, "--mode=block", "sleep", "infinity"] : null;
    inhibitorProcess.setCommand(command);
  }

  onNativeInhibitorAvailableChanged: {
    Logger.d("IdleInhibitor", "Native inhibitor available:", nativeInhibitorAvailable);
    reconcileFallback();
  }

  Helpers.ProcessLease {
    id: inhibitorProcess
    onFailed: error => Logger.w("IdleInhibitor", error)
    onStarted: command => Logger.d("IdleInhibitor", "Inhibitor process started successfully")
  }

  Timer {
    id: inhibitorTimeout
    repeat: true
    interval: 1000 // 1 second
    onTriggered: function () {
      if (timeout == null) {
        inhibitorTimeout.stop();
        return;
      }

      timeout -= 1;
      if (timeout <= 0) {
        removeManualInhibitor();
        return;
      }
    }
  }

  // Manual toggle for user control
  function manualToggle() {
    // clear any existing timeout
    timeout = null;
    if (activeInhibitors.includes("manual")) {
      removeManualInhibitor();
      return false;
    } else {
      addManualInhibitor(null);
      return true;
    }
  }

  function changeTimeout(delta) {
    if (timeout == null && delta < 0) {
      // no inhibitor, ignored
      return;
    }

    if (timeout == null && delta > 0) {
      // enable manual inhibitor and set timeout
      addManualInhibitor(timeout + delta);
      return;
    }

    if (timeout + delta <= 0) {
      // disable manual inhibitor
      removeManualInhibitor();
      return;
    }

    if (timeout + delta > 0) {
      // change timeout
      addManualInhibitor(timeout + delta);
      return;
    }
  }

  function removeManualInhibitor() {
    if (timeout !== null) {
      timeout = null;
      if (inhibitorTimeout.running) {
        inhibitorTimeout.stop();
      }
    }

    if (activeInhibitors.includes("manual")) {
      removeInhibitor("manual");
      ToastService.showNotice(I18n.tr("tooltips.keep-awake"), I18n.tr("common.disabled"), "keep-awake-off");
      Logger.i("IdleInhibitor", "Manual inhibition disabled");
    }
  }

  function addManualInhibitor(timeoutSec) {
    if (!activeInhibitors.includes("manual")) {
      addInhibitor("manual", "Manually activated by user");
      ToastService.showNotice(I18n.tr("tooltips.keep-awake"), I18n.tr("common.enabled"), "keep-awake-on");
    }

    if (timeoutSec === null && timeout === null) {
      Logger.i("IdleInhibitor", "Manual inhibition enabled");
      return;
    } else if (timeoutSec !== null && timeout === null) {
      timeout = timeoutSec;
      inhibitorTimeout.start();
      Logger.i("IdleInhibitor", "Manual inhibition enabled with timeout:", timeoutSec);
      return;
    } else if (timeoutSec !== null && timeout !== null) {
      timeout = timeoutSec;
      Logger.i("IdleInhibitor", "Manual inhibition timeout changed to:", timeoutSec);
      return;
    } else if (timeoutSec === null && timeout !== null) {
      timeout = null;
      inhibitorTimeout.stop();
      Logger.i("IdleInhibitor", "Manual inhibition timeout cleared");
      return;
    }
  }
}
