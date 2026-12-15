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

  function captureBatch(kind) {
    return isCurrent(kind) ? _policyBatches[kind].token : null;
  }

  function ownsBatch(kind, token) {
    return token != null && captureBatch(kind) === token;
  }

  function _settlePolicy(kind, batch, projected) {
    if (_policyBatches[kind] !== batch)
      return;
    batch.ok = batch.ok && projected;
    if (--batch.remaining !== 0)
      return;
    _policyBatches = Object.assign({}, _policyBatches, {
                                     [kind]: {
                                       ready: batch.ok,
                                       token: batch.token
                                     }
                                   });
    if (!batch.ok)
      Logger.w("SettingsWidgetPolicies", "Could not publish placement policy:", kind);
  }

  function _submitPolicies(kind, ids, metadata) {
    const batch = {
      remaining: ids.length,
      ok: true,
      ready: false,
      token: ({})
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
    function entries(registry, entryPoint) {
      const isBar = entryPoint === "barWidget";
      var ids = Object.keys(registry.widgets);
      // Disabled plugins still own their saved placement rows, independent
      // of component registration. Enabled bar failures keep placeholders.
      var retained = Object.create(null);
      for (const [plugin, manifest] of Object.entries(root.pluginRegistry.installedPlugins)) {
        const disabled = !root.pluginRegistry.isPluginEnabled(plugin);
        if (!isBar && !(disabled && manifest.entryPoints?.[entryPoint]))
          continue;
        const id = "plugin:" + plugin;
        retained[id] = disabled ? manifest.metadata || {} : null;
        if (!ids.includes(id))
          ids.push(id);
      }
      return ids.map(function entry(key) {
        const metadata = isBar ? registry.widgetMetadata[key] ?? retained[key] : null;
        return {
          key: key,
          available: registry.hasWidget(key),
          retain: key in retained,
          normalize: metadata != null,
          defaults: metadata || {}
        };
      });
    }
    var bar = {
      ready: true,
      entries: entries(BarWidgetRegistry, "barWidget")
    };
    var shortcuts = {
      ready: true,
      entries: entries(ControlCenterWidgetRegistry, "controlCenterWidget")
    };
    var desktop = {
      ready: true,
      entries: entries(DesktopWidgetRegistry, "desktopWidget")
    };
    _submitPolicies("bar", ["bar-left", "bar-center", "bar-right", "screen-left", "screen-center", "screen-right"], bar);
    _submitPolicies("controlCenter", ["shortcuts-left", "shortcuts-right"], shortcuts);
    _submitPolicies("desktop", ["desktop-widgets"], desktop);
  }
}
