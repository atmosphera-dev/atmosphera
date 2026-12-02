import QtQuick

// An anchor QObject can survive while its delegate represents another entity.
// Callers can expose a stable presentationIdentity; otherwise watch the
// delegate's modelData role for replacement without comparing Qt wrappers.
QtObject {
  id: root

  property Item anchorItem: null
  property Item physicalAnchor: null
  property var identity: undefined
  property bool armed: false
  readonly property bool _explicitIdentity: anchorItem !== null && "presentationIdentity" in anchorItem
  readonly property bool _implicitRole: anchorItem !== null && !_explicitIdentity && "modelData" in anchorItem
  property bool _roleReplaced: false
  readonly property bool valid: armed && anchorItem !== null && physicalAnchor !== null && !_roleReplaced && (!_explicitIdentity || _presentationIdentity(anchorItem) === identity)

  property QtObject _roleObserver: Connections {
    target: root._implicitRole ? root.anchorItem : null
    enabled: root.armed
    ignoreUnknownSignals: true
    function onModelDataChanged() {
      root._roleReplaced = true;
    }
  }

  signal invalidated
  onValidChanged: {
    if (armed && !valid)
      invalidated();
  }

  // Only delegates with an explicit identity expose this property, not Item.
  function _presentationIdentity(item: var): var {
    return item.presentationIdentity;
  }

  function request(item, requestedIdentity, physicalItem) {
    armed = false;
    anchorItem = item;
    physicalAnchor = physicalItem === undefined ? item : physicalItem;
    identity = requestedIdentity === undefined && _explicitIdentity ? _presentationIdentity(anchorItem) : requestedIdentity;
    // A caller supplying an expected identity still requires an initial match.
    _roleReplaced = _implicitRole && requestedIdentity !== undefined && anchorItem.modelData !== requestedIdentity;
    armed = true;
    if (!valid)
      invalidated();
  }

  function cancel() {
    armed = false;
    anchorItem = null;
    physicalAnchor = null;
    identity = undefined;
  }
}
