import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.Settings
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root
  readonly property var keys: JSON.parse(Quickshell.env("SNAPSHOT_FIXTURE_KEYS"))
  readonly property var stalledKeys: [keys["bad-one"], keys["bad-two"]]
  readonly property string stalledText: "The plugin source stopped responding. Try again later."
  property var oldRuntimes: ({})
  property var errors: []
  property var summaries: []
  property var localToasts: []
  property bool healthyPublished: false
  property string step: "startup"

  SettingsBootstrap {}

  Window {
    id: surface
    visible: true
    width: 900
    height: 900
    title: "Plugin source fault regression"
    SettingsContent {
      id: settingsContent
      anchors.fill: parent
      requestedTab: SettingsPanel.Tab.Plugins
      screen: Quickshell.screens[0]
      feedback: QtObject {
        function showToast(item, options) {
          root.localToasts.push(options);
          return true;
        }
      }
    }
  }

  Component.onCompleted: Service.pluginContainer = surface.contentItem

  Connections {
    target: ToastService
    function onNotify(title, description, icon, type) {
      if (description === root.expectedSummary())
        root.summaries.push({
                              kind: type,
                              description
                            });
      else if (type === "error")
        root.errors.push(description);
    }
  }

  Process {
    id: awaitOffline
    command: ["timeout", "6s", "bash", "-c", 'until test -f "$0"; do sleep .05; done', Quickshell.env("SNAPSHOT_FIXTURE_OFFLINE")]
    onExited: (code, status) => {
      if (root.check(code === 0 && status === 0, "fixture did not go offline")) {
        root.step = "rollback";
        root.check(Service.rollbackPlugin(root.keys.valid), "offline rollback not admitted");
      }
    }
  }

  function check(condition, message) {
    if (!condition) {
      console.error("PLUGIN_SOURCE_SETTINGS_FAIL: " + message);
      Qt.exit(2);
    }
    return condition;
  }

  function find(item, predicate) {
    if (!item)
      return null;
    if (predicate(item))
      return item;
    for (const child of item.children || []) {
      const found = find(child, predicate);
      if (found)
        return found;
    }
    return null;
  }

  function runtime(key) {
    return Service.getPluginAPI(key)?.mainInstance;
  }

  function version(key) {
    return Registry.getPluginManifest(key)?.version;
  }

  function sameOldRuntime(key) {
    return runtime(key) === oldRuntimes[key] && version(key) === "0.9.0";
  }

  function startBatch() {
    for (const key of Object.values(keys))
      oldRuntimes[key] = runtime(key);
    const button = find(settingsContent.activeTabContent, item => item.isUpdating !== undefined && item.updateCount !== undefined);
    if (!check(button?.enabled && button.updateCount === 4, "real Update All button did not offer four updates"))
      return;
    step = "batch";
    button.clicked();
  }

  function observeHealthyPublication() {
    if (!check(stalledKeys.every(key => !Service.getPluginError(key) && sameOldRuntime(key)) && Service.updatingAllPlugins, "failed source settled before the healthy one published"))
      return;
    healthyPublished = true;
    console.log("HEALTHY_SOURCE_PUBLISHED");
    settingsContent.selectTabById(SettingsPanel.Tab.General);
    step = "away";
  }

  function expectedSummary() {
    return I18n.tr("panels.plugins.update-all-summary", {
                     updated: 1,
                     failed: 3,
                     unchanged: 0
                   });
  }

  function observeSummaryAway() {
    if (!check(!find(settingsContent, item => item.isUpdating !== undefined && item.updateCount !== undefined), "left Plugins but the batch starter is still mounted"))
      return;
    if (!check(healthyPublished && summaries.length === 1 && summaries[0].kind === "error" && !localToasts.length, "service did not deliver one mixed batch summary after switching tabs"))
      return;
    console.log("PLUGIN_SOURCE_SUMMARY_AFTER_TAB_SWITCH");
    settingsContent.selectTabById(SettingsPanel.Tab.Plugins);
    step = "return";
  }

  function verifyRows() {
    for (const key of stalledKeys) {
      const row = find(settingsContent.activeTabContent, item => item.objectName === "plugin-load-error-" + key);
      if (!check(row?.visible && row.text === stalledText && sameOldRuntime(key), "stalled Installed row did not preserve and explain its old runtime"))
        return;
    }
    if (!check(sameOldRuntime(keys.invalid) && !!Service.getPluginError(keys.invalid) && version(keys.valid) === "1.0.0", "per-plugin failure prevented valid sibling publication or retired the old runtime"))
      return;
    if (!check(errors.length === 2 && errors.filter(message => message.includes(stalledText)).length === 1 && !JSON.stringify([errors, summaries, stalledKeys.map(key => Service.getPluginError(key))]).includes("Git stopped making progress"), "duplicate toast or raw diagnostic reached UI"))
      return;
    step = "waiting-offline";
    awaitOffline.running = true;
  }

  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      if (root.step === "startup" && I18n.isLoaded && Settings.isLoaded) {
        settingsContent.initialize();
        root.step = "ready";
      } else if (root.step === "ready" && Service.pluginsFullyLoaded && Object.values(root.keys).every(root.runtime) && Object.keys(Service.pluginUpdates).length === 4 && root.find(settingsContent.activeTabContent, item => item.isUpdating !== undefined && item.updateCount !== undefined))
        root.startBatch();
      else if (root.step === "batch") {
        if (!root.healthyPublished && root.version(root.keys.valid) === "1.0.0" && root.runtime(root.keys.valid))
          root.observeHealthyPublication();
      } else if (root.step === "away" && !Service.updatingAllPlugins) {
        root.observeSummaryAway();
      } else if (root.step === "return" && root.find(settingsContent.activeTabContent, item => item.objectName === "plugin-load-error-" + root.stalledKeys[0])) {
        root.verifyRows();
      } else if (root.step === "rollback" && root.version(root.keys.valid) === "0.9.0" && Service.canPresentPlugin(root.keys.valid)) {
        console.log("PLUGIN_SOURCE_SETTINGS_PASS");
        Qt.quit();
      }
    }
  }
}
