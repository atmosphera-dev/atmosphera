import QtQuick
import Quickshell
import qs.Commons
import qs.Services
import qs.Services.Plugins

ShellRoot {
  id: root

  readonly property string key: Registry.generateCompositeKey("retirement-fixture", Quickshell.env("INSTALL_RETIREMENT_CATALOG"))
  property var events: []

  SettingsBootstrap {}

  property Item container: Item {}

  Component.onCompleted: {
    Version.versionKnown = true;
    Service.pluginContainer = root.container;
  }

  function check(condition, message) {
    if (!condition) {
      console.error("INSTALL_RETIREMENT: " + message + ": " + JSON.stringify(root.events));
      Qt.exit(2);
    }
    return condition;
  }

  function install(candidate) {
    if (!root.check(!Registry.isPluginDownloaded(root.key) && !Service.isPluginLoaded(root.key), "fixture must start uninstalled"))
      return;
    root.check(Service.installPlugin(candidate, false, function (success, error, registeredKey) {
      if (!root.check(success && registeredKey === root.key && Registry.isPluginDownloaded(root.key) && !Service.isPluginLoaded(root.key), "publish must precede first load: " + error))
        return;
      root.events.push("installed");
      root.check(Service.enablePlugin(root.key, true), "first enable refused");
    }), "install refused");
  }

  function checkFirstLoad() {
    if (!root.check(root.events.join() === "installed,enabled,loaded" && !!Service.getPluginAPI(root.key)?.mainInstance, "first activation must serve Main without unloading"))
      return;
    if (!root.check(Service.disablePlugin(root.key) && !Service.isPluginLoaded(root.key), "disable must retire the runtime"))
      return;
    root.check(Service.enablePlugin(root.key, true), "re-enable refused");
  }

  function checkPendingRetirement() {
    if (!root.check(Service.disablePlugin(root.key), "disable before pending-load unit refused"))
      return;
    Service.loadPluginSettings(root.key, function (values) {
      const owner = Service._settingsOwners[root.key];
      if (!root.check(values !== null && !!owner && !Service.isPluginLoaded(root.key), "settings owner should open without a runtime"))
        return;
      const eventsBefore = root.events.join();
      let settled = false;
      Service.loadPlugin(root.key, null, function (result) {
        if (root.check(result.status === "failed" && result.error.code === "plugin-load-cancelled" && settled && root.events.join() === eventsBefore, "retirement must cancel pending load without emitting unload")) {
          console.log("INSTALL_RETIREMENT_UNIT: PASS");
          Qt.exit(0);
        }
      });
      if (!root.check(!!Service._pluginLoads[root.key] && !Service.isPluginLoaded(root.key), "load should be pending before runtime registration"))
        return;
      Service.unloadPlugin(root.key, true, function (result) {
        settled = root.check(!settled && result.status === "nothing_to_save" && owner.closed && !Service._settingsOwners[root.key] && !Service._pluginLoads[root.key] && !Service._pluginLoadGenerations[root.key], "retirement must settle once after clearing pending load and closing settings");
      });
    });
  }

  Connections {
    target: Service

    function onPluginEnabled(pluginId) {
      if (pluginId === root.key)
        root.events.push("enabled");
    }

    function onPluginDisabled(pluginId) {
      if (pluginId === root.key)
        root.events.push("disabled");
    }

    function onPluginUnloaded(pluginId) {
      if (pluginId === root.key)
        root.events.push("unloaded");
    }

    function onPluginLoaded(pluginId) {
      if (pluginId !== root.key)
        return;
      root.events.push("loaded");
      if (root.events.length === 3) {
        Qt.callLater(root.checkFirstLoad);
      } else if (root.check(root.events.join() === "installed,enabled,loaded,unloaded,disabled,enabled,loaded" && !!Service.getPluginAPI(root.key)?.mainInstance, "re-enable must load after disable")) {
        console.log("INSTALL_RETIREMENT: PASS");
        Qt.callLater(root.checkPendingRetirement);
      }
    }
  }

  Timer {
    interval: 50
    running: true
    repeat: true
    onTriggered: {
      const candidate = Service.findAvailablePlugin(root.key);
      if (Settings.isLoaded && candidate) {
        stop();
        root.install(candidate);
      }
    }
  }
}
