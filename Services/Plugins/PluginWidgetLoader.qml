import QtQuick
import "PluginContract.js" as PluginContract
import qs.Services.Plugins as Plugins

// Owns the placed plugin entry, not its placement. When there is no selected
// plugin component the caller may supply a core source or a placeholder.
Loader {
  id: root

  required property string entryPoint
  property string pluginKey: ""
  property var pluginSelection: null
  property var pluginApi: null
  property var pluginContext: null
  required property string surfaceHostId
  required property string surfaceHostKind
  property var surfacePlacement: ({})
  readonly property Item _visualItem: item as Item

  property bool _complete: false
  property var _attempt: null
  readonly property bool _apiAdmitted: PluginContract.acceptsApi(entryPoint, pluginApi) && pluginApi.pluginId === pluginKey && PluginContract.placementReady(pluginApi)
  property bool _attemptFailed: false
  readonly property bool failed: _attemptFailed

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

  onPluginSelectionChanged: _updateSelection()
  onPluginKeyChanged: _updateSelection()
  onPluginApiChanged: _updateSelection()
  on_ApiAdmittedChanged: _updateSelection()
  onActiveChanged: _updateSelection()
  onPluginContextChanged: syncPluginContext()
  onStatusChanged: {
    if (status === Loader.Error)
      _fail(_attempt);
  }

  Component.onCompleted: {
    _complete = true;
    _updateSelection();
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
    // Independently bound placement/key/registry changes may arrive in any
    // order. Only admit the settled tuple, including on cold API publication.
    Qt.callLater(root._startAttempt);
  }

  function _isCurrent(attempt) {
    return !!attempt && active && _apiAdmitted && pluginSelection === attempt.selection && pluginKey === attempt.key && pluginApi === attempt.api;
  }

  function _startAttempt() {
    const selection = pluginSelection;
    const component = selection?.component;
    if (!active || !pluginKey || !component || !_apiAdmitted || _attempt)
      return;

    const attempt = {
      "key": pluginKey,
      "selection": selection,
      "component": component,
      "api": pluginApi,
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
    // them. Loader.setSource uses the URL from the exact registry selection.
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
