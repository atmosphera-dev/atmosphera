import QtQuick
import Quickshell
import Quickshell.Io
import qs.Modules.Panels.Settings.Tabs.Plugins
import qs.Services.Actions
import qs.Services.Control
import qs.Services.Plugins

Item {
  id: root

  property string observedSource: ""
  property int fetchStarts: 0
  property var availableRefreshResult: null

  Loader {
    id: availableTab
    active: false
    visible: false
    sourceComponent: AvailableSubTab {}
  }

  Connections {
    target: Service
    enabled: root.observedSource !== "" && root.availableRefreshResult === null

    function onActiveFetchesChanged() {
      if (Object.keys(Service.activeFetches).length > 0)
        root.fetchStarts++;
    }

    function onAvailablePluginsChanged() {
      if (Service.availablePlugins.some(row => row.source.url === root.observedSource))
        Qt.callLater(root.observeAfterPublication);
    }
  }

  function observeAfterPublication() {
    // Give any work queued by catalog consumers a turn before reading the count.
    Qt.callLater(function () {
      root.availableRefreshResult = root.fetchStarts;
    });
  }

  IpcHandler {
    target: "catalogProbe"

    function snapshot(): string {
      return JSON.stringify({
                              ready: Service.pluginsFullyLoaded,
                              fetching: Object.keys(Service.activeFetches).length > 0,
                              manual: Service.updateCheckResult,
                              availableRefreshStarts: root.availableRefreshResult,
                              catalog: Service.availablePlugins.map(row => ({
                                id: row.id,
                                source: row.source.url,
                                enabled: row.enabled,
                                downloaded: row.downloaded
                              }))
    });
  }

  function addSource(name: string, url: string) {
    Registry.addPluginSource(name, url);
  }

  function removeSource(url: string) {
    Registry.removePluginSource(url);
  }

  function refresh() {
    Service.refreshAvailablePlugins();
  }

  function manualRefresh() {
    Service.checkForUpdates();
  }

  function observeAvailableRefresh(url: string) {
    availableTab.active = true;
    root.observedSource = url;
    Registry.addPluginSource("Available tab fixture", url);
  }

  function tableRejectsMalformed(): bool {
    try {
      LegacyPanelCommands.parse("legacy\ttoggle\ttogglePanel\tduplicate-probe\t1.0.0");
    } catch (error) {
      return true;
    }
    return false;
  }

  function legacyCorner(): bool {
    return IPCService.invokePanelCommand("atmosphera ipc niriWindowsMap toggle", Quickshell.screens[0].name);
  }

  function fixtureInstall(url: string) {
    const row = Service.availablePlugins.find(plugin => plugin.source.url === url);
    Service.installPlugin(row, false);
  }

  function quit() {
    Qt.quit();
  }
}
}
