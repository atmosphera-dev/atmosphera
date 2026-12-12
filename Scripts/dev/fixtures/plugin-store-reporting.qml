import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.Plugins
import qs.Services.Control
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root
  readonly property string failedKey: Quickshell.env("REPORTING_PREFIX") + "fail-target"
  readonly property string goodKey: Quickshell.env("REPORTING_PREFIX") + "good-target"
  readonly property string installKey: Quickshell.env("REPORTING_PREFIX") + "install-target"
  property string step: "startup"
  property var oldRuntime: null
  property var errors: []
  property var summaries: []
  property var localToasts: []
  property var callbackModel: null
  property var publishedSignals: []
  property bool updateFailedDuringLoad: false

  SettingsBootstrap {}
  Window {
    id: surface
    visible: true
    width: 900
    height: 900
    title: "Plugin store reporting regression"
    InstalledSubTab {
      id: installed
      width: 850
      feedback: QtObject {
        function showToast(item, options) {
          root.localToasts.push(options);
          return true;
        }
      }
    }
  }
  Component.onCompleted: {
    Service.pluginContainer = surface.contentItem;
    IPCService.init(null);
  }
  Connections {
    target: Service
    function onPluginLoadError(pluginId, entryPoint, error) {
      root.publishedSignals.push([pluginId, entryPoint, error]);
    }
  }
  Connections {
    target: ToastService
    function onNotify(title, description, icon, type) {
      if (description === root.batchMessage(1, 1) || description === root.batchMessage(0, 2))
        root.summaries.push({
                              kind: type,
                              description
                            });
      else if (type === "error")
        root.errors.push(description);
    }
  }
  Connections {
    target: IconRegistry
    function onIconSetsChanged() {
      if (root.updateFailedDuringLoad || !IconRegistry.iconSets[root.goodKey])
        return;
      // This signal runs inside the icons callback, before it settles the load.
      if (!root.check(Service.lifecycleFor(root.goodKey).phase === "loading" && !Service.loadedPlugins[root.goodKey], "icons registered outside an active load"))
        return;
      root.updateFailedDuringLoad = true;
      Service.recordPluginOperationError(root.goodKey, "update", {
                                           messageKey: "panels.plugins.store-source-stalled",
                                           params: {}
                                         });
    }
  }

  function check(condition, message) {
    if (!condition) {
      console.error("PLUGIN_REPORTING_FAIL: " + message);
      Qt.exit(2);
    }
    return condition;
  }

  function find(item, predicate) {
    if (predicate(item))
      return item;
    for (const child of item.children || []) {
      const found = find(child, predicate);
      if (found)
        return found;
    }
    return null;
  }

  function singleFinished(success, model) {
    if (!check(!JSON.stringify(Array.from(arguments)).includes("diagnostic-sentinel"), "diagnostic reached an update callback argument"))
      return;
    if (!check(!success && model?.messageKey === "panels.plugins.store-source-stalled", "callback did not carry safe presentation"))
      return;
    const result = arguments[2];
    if (!check(result?.status === "failed" && result.presentation === model && Object.keys(result).sort().join(",") === "presentation,status", "update callback exposed internal result fields"))
      return;
    root.callbackModel = model;
    Qt.callLater(startBatch);
  }

  function checkLoadOverlap() {
    const error = Service.getPluginError(root.goodKey);
    return check(root.updateFailedDuringLoad, "did not overlap the load with an update failure") && check(Service.loadedPlugins[root.goodKey]?.serving === true, "an update failure prevented a healthy load from serving") && check(error?.entryPoint === "update" && error.error === "The plugin source stopped responding. Try again later.",
                                                                                                                                                                                                                                     "healthy load erased the translated update failure");
  }

  function checkUpdateMismatch() {
    const runtime = Service.getPluginAPI(root.goodKey).mainInstance;
    const rejected = (model, result) => model?.messageKey === "panels.plugins.store-version-mismatch" && result.status === "failed" && Service.getPluginAPI(root.goodKey)?.mainInstance === runtime && Registry.getPluginManifest(root.goodKey)?.version === "1.0.0";
    Service.updatePlugin(root.goodKey, (success, model, result) => {
      if (!check(!success && rejected(model, result), "single update admitted a different version"))
        return;
      Service.updateAllPlugins(summary => {
        const model = Service.getPluginError(root.goodKey)?.presentation;
        if (!check(summary.updated === 0 && summary.failed === 2 && summary.unchanged === 0 && rejected(model, {
                                                                                                          status: "failed"
                                                                                                        }), "batch counted a mismatched payload as updated or retired the runtime"))
          return;
        console.log("PLUGIN_REPORTING_PASS");
        Qt.quit();
      });
    });
  }

  function startBatch() {
    const row = find(installed, item => item.objectName === "plugin-load-error-" + root.failedKey);
    const expected = Service.pluginOperationMessage(root.callbackModel);
    if (!check(row?.visible && row.text === expected && expected === "The plugin source stopped responding. Try again later.", "real Installed row differs from safe translated message"))
      return;
    if (!check(root.errors.length === 1 && root.errors[0].includes(expected) && root.localToasts.length === 0, "duplicate or missing failure toast"))
      return;
    if (!check(Service.getPluginAPI(root.failedKey)?.mainInstance === root.oldRuntime && Registry.getPluginManifest(root.failedKey)?.version === "1.0.0", "failed stage changed serving revision"))
      return;
    const button = find(installed, item => item.isUpdating !== undefined && item.updateCount !== undefined);
    if (!check(!!button && button.enabled, "Update All button unavailable"))
      return;
    root.step = "batch";
    button.clicked();
  }

  function batchMessage(updated, failed) {
    return I18n.tr("panels.plugins.update-all-summary", {
                     updated,
                     failed,
                     unchanged: 0
                   });
  }

  function finishBatch() {
    if (!check(!Service.updatingAllPlugins && !root.localToasts.length && root.summaries.length === 1 && root.summaries[0].kind === "error" && root.summaries[0].description === root.batchMessage(1, 1), "batch did not present truthful summary once"))
      return;
    if (!check(root.errors.length === 2 && Registry.getPluginManifest(root.failedKey)?.version === "1.0.0" && Registry.getPluginManifest(root.goodKey)?.version === "1.1.0" && !!Service.getPluginAPI(root.goodKey)?.mainInstance, "mixed batch did not preserve failed row and load successful row"))
      return;
    if (!check(!Service.getPluginError(root.goodKey), "successful update did not clear the prior update failure"))
      return;
    if (!check(!JSON.stringify([root.callbackModel, root.errors, root.localToasts, root.summaries, Service.getPluginError(root.failedKey)]).includes("diagnostic-sentinel"), "diagnostic reached a public model"))
      return;
    check(Service.installPlugin(Service.findAvailablePlugin(root.installKey), false, installFinished), "install fixture not admitted");
  }

  function installFinished(success, model, key, result) {
    if (!check(!success && key === root.installKey && model?.messageKey === "panels.plugins.store-source-stalled" && result?.status === "failed" && !JSON.stringify(Array.from(arguments)).includes("diagnostic-sentinel"), "unsafe install callback or missing plugin key"))
      return;
    check(Service.uninstallPlugin(root.failedKey, removeFinished), "remove fixture not admitted");
  }

  function removeFinished(success, model, result) {
    if (!check(!success && model?.messageKey === "panels.plugins.store-filesystem" && result?.status === "failed" && !JSON.stringify(Array.from(arguments)).includes("diagnostic-sentinel"), "unsafe remove callback"))
      return;
    root.step = "rollback";
    check(Service.rollbackPlugin(root.failedKey), "rollback fixture not admitted");
  }

  Process {
    id: ipc
    command: ["timeout", "5s", "qs", "--no-color", "ipc", "--pid", String(Quickshell.processId), "call", "plugin", "install", root.installKey]
    stdout: StdioCollector {
      id: reply
    }
    stderr: StdioCollector {
      id: ipcError
    }
    onExited: (code, status) => {
      if (root.check(code === 0 && status === 0 && reply.text.trim() === "installing (async): " + root.installKey && !ipcError.text.includes("diagnostic-sentinel"), "IPC admission reply was not safe"))
        root.step = "ipc-replied";
    }
  }

  function finishReporting() {
    if (!check(!JSON.stringify([root.errors, root.localToasts, root.publishedSignals, Service.getPluginError(root.failedKey), Service.getPluginError(root.installKey)]).includes("diagnostic-sentinel"), "diagnostic escaped to a row, toast, or signal"))
      return;
    if (!check(root.errors.length === 6 && root.publishedSignals.length === 0 && Registry.getPluginManifest(root.failedKey)?.version === "1.0.0" && !Registry.isPluginDownloaded(root.installKey), "failure signal, toast count, or recovered selection wrong"))
      return;
    console.log("PLUGIN_REPORTING_PASS");
    Qt.quit();
  }

  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      if (root.step === "startup" && I18n.isLoaded && I18n.publishedLanguage === Quickshell.env("REPORTING_LANGUAGE") && Service.pluginsFullyLoaded && Service.getPluginAPI(root.failedKey)?.mainInstance && Service.getPluginAPI(root.goodKey)?.mainInstance && Object.keys(Service.pluginUpdates).length === 2) {
        if (!root.checkLoadOverlap())
          return;
        if (Quickshell.env("REPORTING_MISMATCH")) {
          root.step = "mismatch";
          root.checkUpdateMismatch();
          return;
        }
        root.step = "single";
        root.oldRuntime = Service.getPluginAPI(root.failedKey).mainInstance;
        Service.updatePlugin(root.failedKey, root.singleFinished);
      } else if (root.step === "batch" && root.summaries.length) {
        root.step = "complete";
        root.finishBatch();
      } else if (root.step === "rollback" && root.errors.length >= 5) {
        root.step = "ipc";
        ipc.running = true;
      } else if (root.step === "ipc-replied" && root.errors.length >= 6) {
        root.step = "complete";
        root.finishReporting();
      }
    }
  }
}
