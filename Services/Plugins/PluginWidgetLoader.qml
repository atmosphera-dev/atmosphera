import QtQuick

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

  onPluginComponentChanged: _updateSelection()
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
    const component = active && pluginKey ? pluginComponent : null;
    if (_attempt && _attempt.component === component && _attempt.key === pluginKey)
      return;
    if (_attempt) {
      _attempt = null;
      sourceComponent = null;
    }
    if (!component)
      return;

    const attempt = {
      "key": pluginKey,
      "component": component,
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
    setSource(attempt.url, PluginLoader.initialProperties(entryPoint, attempt.url, pluginApi, pluginContext));
  }

  function _fail(attempt) {
    if (!attempt || attempt.failed)
      return;
    attempt.failed = true;
    PluginLoader.recordLoadFailure(attempt.key, entryPoint, attempt.component, attempt.url);
  }

  function syncPluginContext() {
    if (_attempt && !_attempt.failed)
      PluginLoader.applyLateContext(item, entryPoint, pluginContext, {});
  }
}
