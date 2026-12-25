import QtQuick
import "PluginContract.js" as PluginContract
import qs.Commons
import qs.Services.Plugins as Plugins

// Owns the placed plugin entry, not its placement. When there is no selected
// plugin component the caller may supply a core source or a placeholder.
Loader {
  id: root

  required property string entryPoint
  property var pluginEntry: null
  property var pluginContext: null
  required property string surfaceHostId
  required property string surfaceHostKind
  property var surfacePlacement: ({})
  // Shown while the settings of the placement can't be opened.
  property Component failureSign: null
  readonly property Item _visualItem: item as Item

  property bool _complete: false
  property var _attempt: null
  readonly property bool _apiAdmitted: _admits(pluginEntry)
  readonly property var mountedApi: _isCurrent(_attempt) && item ? _attempt.api : null
  property bool _attemptFailed: false
  readonly property bool failed: _attemptFailed
  readonly property bool placementFailed: active && PluginContract.placementFailed(pluginEntry?.api)
  // {key, placement} of the last failure, also after its sign is gone
  property var _failure: null
  readonly property bool _failureStands: !!_failure && (pluginEntry ? pluginEntry.key === _failure.key : Plugins.PluginInstances.holdsPlace(_failure.key, _failure.placement))

  PluginSurfaceObservation {
    registry: Plugins.Service._surfaceRegistry
    pluginKey: root._attempt?.key ?? ""
    entryPoint: root.entryPoint
    hostId: root.surfaceHostId
    hostKind: root.surfaceHostKind
    placement: root.surfacePlacement
    viewId: root._attempt?.viewId ?? ""
    revisionId: root._attempt?.revisionId ?? null
    mounted: !!root._attempt && hostId !== ""
    status: root._attemptFailed ? "failed" : root.status === Loader.Ready ? "instantiated" : "loading"
    visible: status === "instantiated" && !!root._visualItem?.visible && root._visualItem.opacity > 0 && !!root.Window.window?.visible
  }

  onPluginEntryChanged: _updateSelection()
  on_ApiAdmittedChanged: _updateSelection()
  onActiveChanged: _updateSelection()
  onPlacementFailedChanged: Qt.callLater(root._showPlacementFailure)
  on_FailureStandsChanged: {
    if (!_failureStands)
      _clearPlacementFailure();
  }
  onPluginContextChanged: syncPluginContext()
  onStatusChanged: {
    if (status === Loader.Error)
      _fail(_attempt);
  }

  Component.onCompleted: {
    _complete = true;
    _updateSelection();
    Qt.callLater(root._showPlacementFailure);
  }

  // The sign stays until the next attempt replaces it, so a retry doesn't blink,
  // or until the plugin is disabled or loses this place.
  function _showPlacementFailure() {
    if (!_complete || !placementFailed || _attempt)
      return;
    _failure = {
      key: pluginEntry.key,
      placement: pluginEntry.api.placement
    };
    if (failureSign && sourceComponent === failureSign)
      return;
    Logger.w("PluginLoader", pluginEntry.key + "/" + entryPoint + ": the settings of this placement can't be opened:", pluginEntry.api.settingsError);
    if (failureSign)
      sourceComponent = failureSign;
  }

  function _clearPlacementFailure() {
    if (!_attempt && failureSign && sourceComponent === failureSign)
      sourceComponent = null;
  }

  function _updateSelection() {
    if (!_complete)
      return;
    if (_isCurrent(_attempt))
      return;
    if (_attempt) {
      // Destroy the old item with its own API still installed. Never retarget
      // a live item, even when its replacement will use the same URL.
      _attempt = null;
      sourceComponent = null;
    }
    // Let the loader finish its own state change before starting a new mount.
    Qt.callLater(root._startAttempt);
  }

  function _admits(entry) {
    const api = entry?.api;
    return !!api && api.pluginId === entry.key && PluginContract.acceptsApi(entryPoint, api) && PluginContract.placementReady(api) && Plugins.PluginInstances.ownsResolvedEntry(entryPoint, entry);
  }

  function _isCurrent(attempt) {
    return !!attempt && !!pluginEntry && active && _admits(attempt) && pluginEntry.generation === attempt.generation && pluginEntry.selection === attempt.selection && pluginEntry.key === attempt.key && pluginEntry.api === attempt.api;
  }

  function _startAttempt() {
    const entry = pluginEntry;
    const selection = entry?.selection;
    const component = selection?.component;
    if (!active || !component || !_admits(entry) || _attempt)
      return;

    const attempt = {
      "key": entry.key,
      "generation": entry.generation,
      "selection": selection,
      "component": component,
      "api": entry.api,
      "url": String(component.url),
      "viewId": Plugins.PluginLoader.nextSurfaceId(),
      "revisionId": selection.revisionId,
      "failed": false
    };
    _attemptFailed = false;
    _attempt = attempt;
    if (!attempt.url || component.status !== Component.Ready) {
      _fail(attempt);
      return;
    }

    // Properties must be present during construction when the entry declares
    // them. Loader.setSource uses the URL from the same ready generation.
    const properties = Plugins.PluginLoader.initialProperties(entryPoint, attempt.url, attempt.api, pluginContext);
    if (_isCurrent(attempt))
      setSource(attempt.url, properties);
  }

  function _fail(attempt) {
    if (attempt !== _attempt || !_isCurrent(attempt) || attempt.failed)
      return;
    attempt.failed = true;
    _attemptFailed = true;
    Plugins.PluginLoader.recordLoadFailure(attempt.key, entryPoint, attempt.component, attempt.url);
  }

  function syncPluginContext() {
    if (_isCurrent(_attempt) && !_attempt.failed)
      Plugins.PluginLoader.applyLateContext(item, entryPoint, pluginContext, {});
  }
}
