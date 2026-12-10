import QtQuick
import Quickshell
import qs.Commons
import qs.Services.UI

// Shell composition, not preference loading, owns plugin-dependent policies.
// A lock client can read Settings without constructing the plugin registry.
Scope {
  id: root
  required property var store
  required property bool settingsLoaded
  required property var pluginService
  required property var pluginRegistry
  property var _policyBatches: ({})

  Connections {
    target: root.pluginService
    function onPluginsFullyLoadedChanged() {
      root.update();
    }
    function onPlacementPolicyInputsChanged() {
      root.update();
    }
    function onPluginUnloaded() {
      root.update();
    }
  }
  onSettingsLoadedChanged: update()
  Component.onCompleted: update()

  function isCurrent(kind) {
    return _policyBatches[kind]?.ready === true;
  }

  function _settlePolicy(kind, batch, projected) {
    if (_policyBatches[kind] !== batch)
      return;
    batch.ok = batch.ok && projected;
    if (--batch.remaining !== 0)
      return;
    _policyBatches = Object.assign({}, _policyBatches, {
                                     [kind]: {
                                       ready: batch.ok
                                     }
                                   });
    if (!batch.ok)
      Logger.w("SettingsWidgetPolicies", "Could not publish placement policy:", kind);
  }

  function _submitPolicies(kind, ids, metadata) {
    const batch = {
      remaining: ids.length,
      ok: true,
      ready: false
    };
    _policyBatches = Object.assign({}, _policyBatches, {
                                     [kind]: batch
                                   });
    for (const id of ids) {
      const request = store.updateRecordListPolicy(id, metadata, function policyReceipt(result) {
        root._settlePolicy(kind, batch, result.status === "projected");
      });
      if (!request)
        _settlePolicy(kind, batch, false);
    }
  }

  function update() {
    if (!settingsLoaded || !pluginService.initialized || !pluginService.pluginsFullyLoaded || !BarWidgetRegistry.widgets || Object.keys(BarWidgetRegistry.widgets).length === 0)
      return;
    function entries(registry, normalize, retainInstalled) {
      var ids = Object.keys(registry.widgets);
      // Installed but unloadable bar plugins remain visible placeholders.
      if (retainInstalled) {
        for (var plugin of Object.keys(root.pluginRegistry.installedPlugins)) {
          var id = "plugin:" + plugin;
          if (ids.indexOf(id) === -1 && root.pluginRegistry.isPluginDownloaded(plugin))
            ids.push(id);
        }
      }
      return ids.map(function (key) {
        return {
          key: key,
          available: registry.hasWidget(key),
          retain: retainInstalled && key.startsWith("plugin:") && root.pluginRegistry.isPluginDownloaded(key.substring(7)),
          normalize: normalize && registry.widgetMetadata[key] !== undefined,
          defaults: normalize ? registry.widgetMetadata[key] || {} : {}
        };
      });
    }
    var bar = {
      ready: true,
      entries: entries(BarWidgetRegistry, true, true)
    };
    var shortcuts = {
      ready: true,
      entries: entries(ControlCenterWidgetRegistry, false, false)
    };
    var desktop = {
      ready: true,
      entries: entries(DesktopWidgetRegistry, false, false)
    };
    _submitPolicies("bar", ["bar-left", "bar-center", "bar-right"], bar);
    _submitPolicies("controlCenter", ["shortcuts-left", "shortcuts-right"], shortcuts);
    _submitPolicies("desktop", ["desktop-widgets"], desktop);
  }
}
