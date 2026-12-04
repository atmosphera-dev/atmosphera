import QtQuick
import "PluginContract.js" as PluginContract

// Owns the placed plugin entry, not its placement. When there is no selected
// plugin component the caller may supply a core source or a placeholder.
Loader {
  id: root

  required property string entryPoint
  property string pluginKey: ""
  property Component pluginComponent: null
  property var pluginApi: null
  property var pluginContext: null

  property bool _complete: false
  property var _attempt: null
  readonly property bool _apiAdmitted: PluginContract.acceptsApi(entryPoint, pluginApi) && pluginApi.pluginId === pluginKey

  onPluginComponentChanged: _updateSelection()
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
    return !!attempt && active && _apiAdmitted && pluginComponent === attempt.component && pluginKey === attempt.key && pluginApi === attempt.api;
  }

  function _startAttempt() {
    const component = pluginComponent;
    if (!active || !pluginKey || !component || !_apiAdmitted || _attempt)
      return;

    const attempt = {
      "key": pluginKey,
      "component": component,
      "api": pluginApi,
      "url": String(component.url),
      "failed": false
    };
    _attempt = attempt;
    if (!attempt.url || component.status !== Component.Ready) {
      _fail(attempt);
      return;
    }

    // Properties must be present during construction when the entry declares
    // them. Loader.setSource uses the URL from the exact registry selection.
    const properties = PluginLoader.initialProperties(entryPoint, attempt.url, attempt.api, pluginContext);
    if (_isCurrent(attempt))
      setSource(attempt.url, properties);
  }

  function _fail(attempt) {
    if (attempt !== _attempt || !_isCurrent(attempt) || attempt.failed)
      return;
    attempt.failed = true;
    PluginLoader.recordLoadFailure(attempt.key, entryPoint, attempt.component, attempt.url);
  }

  function syncPluginContext() {
    if (_isCurrent(_attempt) && !_attempt.failed)
      PluginLoader.applyLateContext(item, entryPoint, pluginContext, {});
  }
}
