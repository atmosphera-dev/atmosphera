import QtQuick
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
  property bool _attemptFailed: false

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
    const selection = active && pluginKey ? pluginSelection : null;
    if (_attempt && _attempt.selection === selection && _attempt.key === pluginKey)
      return;
    if (_attempt) {
      _attempt = null;
      sourceComponent = null;
    }
    const component = selection?.component;
    if (!component)
      return;

    const attempt = {
      "key": pluginKey,
      "selection": selection,
      "component": component,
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
    setSource(attempt.url, Plugins.PluginLoader.initialProperties(entryPoint, attempt.url, pluginApi, pluginContext));
  }

  function _fail(attempt) {
    if (!attempt || attempt.failed)
      return;
    attempt.failed = true;
    _attemptFailed = true;
    Plugins.PluginLoader.recordLoadFailure(attempt.key, entryPoint, attempt.component, attempt.url);
  }

  function syncPluginContext() {
    if (_attempt && !_attempt.failed)
      Plugins.PluginLoader.applyLateContext(item, entryPoint, pluginContext, {});
  }
}
