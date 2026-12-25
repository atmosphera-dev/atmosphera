pragma Singleton

import QtQuick
import Quickshell
import "../Plugins/PluginShellRequests.js" as ShellRequests
import "LauncherPresentations.js" as Presentations
import "LauncherToastReceipt.js" as ToastReceipt
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI as UI

Singleton {
  id: root

  signal pluginProviderRegistryUpdated

  // Plugin provider storage
  property var pluginProviders: ({}) // { "plugin:pluginId": component }
  property var pluginProviderMetadata: ({}) // { "plugin:pluginId": metadata }

  // Persistent provider instances — survive LauncherCore destruction/recreation
  // so plugins don't re-parse large datasets on every launcher open.
  property var providerInstances: ({}) // { "plugin:pluginId": instance }

  // Which open launcher shows each persistent instance: provider -> LauncherCore.
  readonly property var _presentations: new Map()

  function init() {
    Logger.i("LauncherProviderRegistry", "Service started");
  }

  function syncLifecycle(pluginId) {
    const entry = PluginInstances.resolveEntry(pluginId, "launcherProvider", null);
    if (entry)
      root.registerPluginProvider(pluginId, entry.selection.component, entry.api.manifest?.metadata, entry.api);
    else if (root.hasProvider("plugin:" + pluginId))
      root.unregisterPluginProvider(pluginId);
  }

  // Register a plugin launcher provider and instantiate it immediately
  function registerPluginProvider(pluginId, component, metadata, pluginApi) {
    const entry = PluginInstances.resolveEntry(pluginId, "launcherProvider", null);
    if (!entry || entry.selection.component !== component || entry.api !== pluginApi) {
      Logger.e("LauncherProviderRegistry", "Cannot register plugin provider: invalid parameters");
      return false;
    }

    var providerId = "plugin:" + pluginId;
    if (pluginProviders[providerId])
      return false;

    // Publish new map objects so QML bindings on these maps re-evaluate.
    // Metadata is assigned before the component map.
    var nextPluginProviderMetadata = Object.assign({}, pluginProviderMetadata);
    nextPluginProviderMetadata[providerId] = metadata || {};
    pluginProviderMetadata = nextPluginProviderMetadata;

    var nextPluginProviders = Object.assign({}, pluginProviders);
    nextPluginProviders[providerId] = component;
    pluginProviders = nextPluginProviders;

    // Instantiate immediately so data loading starts in the background
    if (pluginApi) {
      var instance = PluginLoader.createObject(pluginId, "launcherProvider", component, null, pluginApi, {});
      if (instance && PluginInstances.ownsResolvedEntry("launcherProvider", entry)) {
        var nextProviderInstances = Object.assign({}, providerInstances);
        nextProviderInstances[providerId] = instance;
        providerInstances = nextProviderInstances;
        if (instance.init)
          instance.init();
        Logger.i("LauncherProviderRegistry", "Registered and instantiated plugin provider:", providerId);
      } else {
        instance?.destroy();
        Logger.e("LauncherProviderRegistry", "Failed to instantiate plugin provider:", providerId);
      }
    }

    root.pluginProviderRegistryUpdated();
    return true;
  }

  // Unregister a plugin launcher provider
  function unregisterPluginProvider(pluginId) {
    var providerId = "plugin:" + pluginId;

    if (!pluginProviders[providerId]) {
      Logger.w("LauncherProviderRegistry", "Plugin provider not registered:", providerId);
      return false;
    }

    const instance = providerInstances[providerId];
    if (instance) {
      var nextProviderInstances = Object.assign({}, providerInstances);
      delete nextProviderInstances[providerId];
      providerInstances = nextProviderInstances;
      Presentations.end(_presentations, instance, _callbackReporter(providerId));
      instance.destroy();
    }

    // Publish new map objects so QML bindings on these maps re-evaluate.
    // Metadata is assigned before the component map.
    var nextPluginProviderMetadata = Object.assign({}, pluginProviderMetadata);
    delete nextPluginProviderMetadata[providerId];
    pluginProviderMetadata = nextPluginProviderMetadata;

    var nextPluginProviders = Object.assign({}, pluginProviders);
    delete nextPluginProviders[providerId];
    pluginProviders = nextPluginProviders;

    Logger.i("LauncherProviderRegistry", "Unregistered plugin provider:", providerId);
    root.pluginProviderRegistryUpdated();
    return true;
  }

  // Get list of registered plugin provider IDs
  function getPluginProviders() {
    return Object.keys(pluginProviders);
  }

  // Get the live provider instance by ID
  function getProviderInstance(providerId) {
    return providerInstances[providerId] || null;
  }

  function _providerId(provider) {
    return Object.keys(providerInstances).find(id => providerInstances[id] === provider) || "an unloaded plugin";
  }

  function _callbackReporter(providerId) {
    return (callback, error) => Logger.w("LauncherProviderRegistry", callback, "failed in", providerId, error);
  }

  // Hand a persistent instance to the launcher that opened last. Presenting it
  // again during the same opening changes nothing.
  function presentProvider(provider, launcher): bool {
    return Presentations.present(_presentations, provider, launcher, _callbackReporter(_providerId(provider)));
  }

  // End a launcher's presentation, unless another launcher took over since.
  function retireProvider(provider, launcher): bool {
    return Presentations.retire(_presentations, provider, launcher, _callbackReporter(_providerId(provider)));
  }

  function isToastOriginCurrent(providerId, provider, revision, output): bool {
    return !!provider && !!revision && providerId === "plugin:" + revision.pluginId && !!output && Quickshell.screens.includes(output) && root.getProviderInstance(providerId) === provider && Service.getPluginAPI(revision.pluginId) === revision && Service.canPresentPlugin(revision.pluginId);
  }

  function toastReceiptAdmission(providerId, provider, output): var {
    if (!providerId || !root.isPluginProvider(providerId))
      return null;
    const revision = Service.getPluginAPI(providerId.slice("plugin:".length));
    function current() {
      return root.isToastOriginCurrent(providerId, provider, revision, output);
    }
    function dispatch(options, isCurrent, screen) {
      return UI.ToastService.host.show(options, isCurrent, screen);
    }
    function warn() {
      Logger.w("Launcher", "Ignoring feedback from a stale deferred toast receipt", providerId);
    }
    let receipt = null;
    return function acquire() {
      if (!current())
        return null;
      if (!receipt)
        receipt = ToastReceipt.issue(output, current, dispatch, Date.now, warn);
      return receipt;
    };
  }

  function launcherRequestCapability(providerId, provider, output, active): var {
    const revision = Service.getPluginAPI(providerId.slice("plugin:".length));
    function current() {
      return root.isToastOriginCurrent(providerId, provider, revision, output);
    }
    return function requestLauncher(options, onClosed) {
      if (!active() || !current() || (onClosed !== undefined && typeof onClosed !== "function"))
        return false;
      const request = ShellRequests.launcherRequest(options, revision._ownLauncherQuery);
      return !!request && UI.PanelService.requestLauncher(output, request, onClosed, current);
    };
  }

  // Get provider component by ID
  function getProviderComponent(providerId) {
    return pluginProviders[providerId] || null;
  }

  // Get provider metadata by ID
  function getProviderMetadata(providerId) {
    return pluginProviderMetadata[providerId] || null;
  }

  // Check if ID is a plugin provider
  function isPluginProvider(id) {
    return id.startsWith("plugin:");
  }

  // Check if provider exists
  function hasProvider(providerId) {
    return providerId in pluginProviders;
  }
}
