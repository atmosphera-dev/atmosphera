pragma Singleton

import QtQuick
import Quickshell
import qs.Commons
import qs.Services
import qs.Services.Plugins
import qs.Services.UI

Singleton {
  id: root

  readonly property var pluginStyles: _styles(Service.readyPluginRecords())

  function _styles(records) {
    return records.filter(([_key, record]) => !!record.selections.lockScreen).map(([key, record]) => {
      const manifest = record.runtime.manifest;
      return {
        key,
        name: manifest.metadata?.name ?? manifest.name ?? key
      };
    });
  }

  function selectedEntry() {
    const key = Settings.data.general.lockScreenPlugin;
    return !key || key === "default" || key === "external" ? null : PluginInstances.resolveEntry(key, "lockScreen", null);
  }

  // Migration heal: a configured selection that no longer resolves
  // (e.g. a stale composite key from a renamed source URL) is re-linked
  // by bare id to the installed plugin, or surfaced — never silently
  // dropped to the default.
  Connections {
    target: Service
    function onAllPluginsLoaded() {
      root._healSelection();
    }
  }

  function _healSelection() {
    var configured = Settings.data.general.lockScreenPlugin;
    if (!configured || configured === "" || configured === "default" || configured === "external")
      return;
    if (Registry.installedPlugins[configured])
      return; // resolves

    var bare = configured.replace(/^[a-f0-9]{6}:/, "");
    var installed = Registry.installedPlugins;
    var found = "";
    for (var key in installed) {
      if (key === bare || key.endsWith(":" + bare)) {
        found = key;
        break;
      }
    }
    if (found !== "") {
      Logger.w("LockScreenRegistry", "Lock screen plugin '" + configured + "' not installed; re-linked to '" + found + "'");
      Settings.data.general.lockScreenPlugin = found;
      ToastService.showNotice(I18n.tr("toast.lockscreen-plugin-relinked"), I18n.tr("toast.lockscreen-plugin-relinked-desc", {
                                                                                     "id": bare
                                                                                   }), "preferences-system-power");
    } else {
      Logger.w("LockScreenRegistry", "Lock screen plugin '" + configured + "' not installed; using the built-in lock screen");
      ToastService.showWarningRequest({
                                        "title": I18n.tr("toast.lockscreen-plugin-missing"),
                                        "description": I18n.tr("toast.lockscreen-plugin-missing-desc", {
                                                                 "id": bare
                                                               }),
                                        "durationMs": 5000
                                      });
    }
  }
}
