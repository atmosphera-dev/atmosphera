import QtQuick
import Quickshell
import Quickshell.Io
import qs.Services.Actions
import qs.Services.Control
import qs.Services.Plugins

Item {
  IpcHandler {
    target: "catalogProbe"

    function snapshot(): string {
      return JSON.stringify({
                              ready: Service.pluginsFullyLoaded,
                              fetching: Object.keys(Service.activeFetches).length > 0,
                              manual: Service.updateCheckResult,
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
