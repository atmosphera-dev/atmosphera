import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.Plugins
import qs.Services.Plugins

ShellRoot {
  id: root

  readonly property var keys: JSON.parse(Quickshell.env("LEGACY_WALLPAPER_KEYS"))
  readonly property string supported: keys[0]
  readonly property var unsupported: keys.slice(1)
  property string phase: "startup"
  property bool releaseInstalled: Quickshell.env("LEGACY_WALLPAPER_HOLD_TAB") !== "1"
  property bool pluginsReady: false
  readonly property bool installedReady: pluginsReady && !!installedTab.item
  onInstalledReadyChanged: if (installedReady && phase === "startup")
                             Qt.callLater(root.checkStartup)

  function releaseTab() {
    root.releaseInstalled = true;
  }

  SettingsBootstrap {}

  Loader {
    id: installedTab
    active: Settings.isLoaded && I18n.isLoaded && root.releaseInstalled
    sourceComponent: InstalledSubTab {}
  }

  Connections {
    target: Registry
    function onInitialProfileReadyChanged() {
      if (Registry.initialProfileReady)
        Service.init();
    }
  }

  Connections {
    target: Service
    function onAllPluginsLoaded() {
      root.pluginsReady = true;
      Qt.callLater(root.releaseTab);
    }
    function onUpdateCheckResultChanged() {
      if (Service.updateCheckResult !== null && root.phase === "update")
        Qt.callLater(root.checkUpdate);
    }
  }

  function fail(message) {
    console.error("LEGACY_WALLPAPER_FAIL: " + root.phase + ": " + message);
    Qt.exit(2);
    return false;
  }

  function findItem(item, name) {
    if (item.objectName === name)
      return item;
    for (const child of item.children || []) {
      const found = root.findItem(child, name);
      if (found)
        return found;
    }
    return null;
  }

  function checkInstalled() {
    if (!Service.loadedPlugins[root.supported])
      return root.fail("supported control did not load");
    for (const key of root.unsupported) {
      if (!Registry.isPluginDownloaded(key) || Registry.isPluginEnabled(key) || !Registry.pluginStates[key]?.enabled || Service.loadedPlugins[key])
        return root.fail("expected preserved unsupported state for " + key);
      const reason = installedTab.item && root.findItem(installedTab.item, "plugin-unsupported-" + key);
      if (!reason?.visible || reason.text !== "Unsupported: This wallpaper pack uses an old format. Its files are unchanged.")
        return root.fail("installed tab does not show the translated reason for " + key);
    }
    console.info("LEGACY_WALLPAPER_PASS: " + root.phase);
    return true;
  }

  function checkStartup() {
    if (!root.installedReady || root.phase !== "startup")
      return;
    if (!root.checkInstalled())
      return;
    root.phase = "reload";
    Registry.reloadFromDisk(function verifyReload(result) {
      if (result.status !== "reloaded") {
        root.fail("reload did not finish");
        return;
      }
      Qt.callLater(root.checkReload);
    });
  }

  function checkReload() {
    if (!root.checkInstalled())
      return;
    root.phase = "update";
    Service.checkForUpdates();
  }

  function checkUpdate() {
    if (Service.updateCheckResult.count !== 1 || Service.updateCheckResult.errors.length || Service.pluginUpdates[root.supported]?.availableVersion !== "2.0.0") {
      root.fail("expected only the newer supported control in the real catalog result");
      return;
    }
    for (const key of root.unsupported) {
      if (Service.pluginUpdates[key] || Service.pluginUpdatesPending[key]) {
        root.fail("legacy pack offered an update: " + key);
        return;
      }
    }
    if (root.checkInstalled())
      Qt.exit(0);
  }

  Timer {
    interval: 15000
    running: true
    onTriggered: root.fail("waiting for phase receipt")
  }
}
