import QtQuick
import qs.Widgets

// Content movement is not pointer intent. Keep the last live request until
// the stationary viewport sees an actual change of pointer coordinates.
QtObject {
  id: root
  property var tooltipApi: null
  property bool blocked: false
  property var _current: null
  property var _held: null
  property HostTooltip _route: HostTooltip {
    api: root.tooltipApi
  }

  function showTooltip(item, content, options) {
    var request = {
      item: item,
      identity: item.presentationIdentity,
      content: content,
      options: options || {}
    };
    if (blocked) {
      _held = request;
      return false;
    }
    _current = request;
    _route.show(item, content, request.options.side, request.options.delayMs, request.options.fontFamily);
    return true;
  }
  function updateTooltip(item, content) {
    if (_held && _held.item === item)
      _held = {
        item: item,
        identity: item.presentationIdentity,
        content: content,
        options: _held.options
      };
    if (_current && _current.item === item) {
      _current = {
        item: item,
        identity: item.presentationIdentity,
        content: content,
        options: _current.options
      };
      _route.update(item, content);
    }
  }
  function hideTooltip(item) {
    if (_held && _held.item === item)
      _held = null;
    if (_current && _current.item === item) {
      _route.hide(item, item);
      _current = null;
    }
  }
  function contentMoved() {
    blocked = true;
    if (_current) {
      _held = _current;
      _route.hide(_current.item, _current.item);
      _current = null;
    }
  }
  function pointerMoved() {
    blocked = false;
    var request = _held;
    _held = null;
    if (request && request.item && (request.identity === undefined || request.identity === request.item.presentationIdentity))
      showTooltip(request.item, request.content, request.options);
  }
}
