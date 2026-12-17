pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/DevModeReload.js" as DevModeReload
import "../../Helpers/PluginSourceIdentity.js" as SourceIdentity
import qs.Commons
import qs.Services.UI

Singleton {
  id: root

  readonly property bool active: Quickshell.env("ATMOSPHERA_DEVMODE") === "1"
  readonly property bool enabled: _status?.enabled === true
  readonly property bool safeMode: _status?.safemode?.active === true
  readonly property string safeModeError: _status?.safemode?.errorText ?? ""
  readonly property string safeModeReason: _status?.safemode?.reason ?? ""
  readonly property bool mountBusy: _status?.busy === true || _status?.safemode?.mountBusy === true
  readonly property bool fuseAvailable: _status?.fuseAvailable === true
  readonly property bool nixUnsupported: _status?.nixUnsupported === true
  readonly property string nixUnsupportedReason: _status?.nixUnsupportedReason ?? ""
  readonly property string lowerDir: _status?.lowerDir ?? ""
  readonly property string mergedDir: _status?.mergedDir ?? ""
  readonly property string upperDir: _status?.upperDir ?? ""
  readonly property string systemVersion: _status?.systemVersion ?? ""
  readonly property string mountVersion: _status?.mountVersion ?? ""
  readonly property bool upstreamVersionChanged: _status?.upstreamVersionChanged === true
  readonly property var overrides: _status?.overrides ?? []
  readonly property string lastReloadError: _lastReloadError
  readonly property string lastActionError: _status?.safemode?.lastActionError ?? ""
  readonly property bool busy: statusProcess.running || actionProcess.running
  readonly property bool statusLoaded: _status !== null

  readonly property string _script: SourceIdentity.systemShellDir(Quickshell.shellDir, Quickshell.env("ATMOSPHERA_SYSTEM_SHELL_DIR")) + "/Scripts/python/devmode.py"
  property var _status: null
  property var _reloadFailure: null
  property string _lastReloadError: ""
  property bool _showStartupNotice: true
  property bool _refreshPending: false

  function init() {
    refreshStatus();
  }

  function refreshStatus() {
    if (statusProcess.running)
      _refreshPending = true;
    else
      statusProcess.running = true;
  }

  function applyStatus(output) {
    try {
      _status = JSON.parse(output);
    } catch (error) {
      Logger.w("DevMode", "Invalid controller status:", String(error));
      return;
    }
    if (_showStartupNotice && safeMode)
      ToastService.showError("Atmosphera is in Safe Mode", "Open Settings > Developer for the startup error and recovery options.");
    _showStartupNotice = false;
  }

  function recordReloadFailure(errorText) {
    const decision = DevModeReload.shouldReportReloadFailure(_reloadFailure, errorText, Date.now());
    _reloadFailure = decision.nextState;
    if (decision.report) {
      _lastReloadError = errorText;
      ToastService.showError("Shell reload failed", "The last working configuration is still running. See Settings > Developer for details.");
    }
  }

  function clearReloadError() {
    _lastReloadError = "";
    _reloadFailure = null;
  }

  function runAction(argumentsList) {
    if (!actionProcess.running) {
      actionProcess.command = ["python3", "-B", _script].concat(argumentsList);
      actionProcess.running = true;
    }
  }

  function enable() {
    runAction(["--detached", "on"]);
  }

  function disable() {
    runAction(["--detached", "off"]);
  }

  function retry() {
    runAction(["--detached", "retry"]);
  }

  function resetFile(relPath) {
    runAction(["--detached", "reset", "--", relPath]);
  }

  function resetAll() {
    runAction(["--detached", "reset", "--all"]);
  }

  function reload() {
    Quickshell.reload(false);
  }

  function dismissSafeMode() {
    runAction(["dismiss-safemode"]);
  }

  function clearActionError() {
    runAction(["dismiss-action-error"]);
  }

  function openMergedFolder() {
    if (mergedDir)
      Quickshell.execDetached(["xdg-open", mergedDir]);
  }

  // The detached worker can finish after dispatch exits or after a shell restart.
  FileView {
    path: root._status?.safemodePath ?? ""
    watchChanges: true
    preload: true
    printErrors: false
    onLoaded: root.refreshStatus()
    onFileChanged: root.refreshStatus()
  }

  Process {
    id: statusProcess
    command: ["python3", "-B", root._script, "status", "--json"]
    stdout: StdioCollector {}
    stderr: StdioCollector {}
    onExited: exitCode => {
      if (exitCode === 0)
        root.applyStatus(stdout.text);
      else
        Logger.w("DevMode", "Controller status failed:", stderr.text.trim());
      if (root._refreshPending) {
        root._refreshPending = false;
        Qt.callLater(root.refreshStatus);
      }
    }
  }

  Process {
    id: actionProcess
    stderr: StdioCollector {}
    onExited: exitCode => {
      if (exitCode !== 0) {
        Logger.w("DevMode", "Controller request failed:", stderr.text.trim());
        ToastService.showError("Developer Mode request failed", "Atmosphera could not start the requested action.");
      }
      root.refreshStatus();
    }
  }
}
