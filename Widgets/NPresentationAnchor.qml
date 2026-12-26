import QtQuick
import "../Helpers/ObjectsInUse.js" as ObjectsInUse
import "../Helpers/PresentationIdentity.js" as PresentationIdentity
import qs.Commons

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
  property bool _identityWarned: false
  readonly property bool valid: armed && anchorItem !== null && physicalAnchor !== null && !_roleReplaced && (!_explicitIdentity || PresentationIdentity.sameExplicitIdentity(identity, _presentationIdentity(anchorItem)))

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
    if (armed && !valid) {
      if (_explicitIdentity)
        _warnInvalidIdentity(_presentationIdentity(anchorItem));
      invalidated();
    }
  }

  Component.onCompleted: ObjectsInUse.hold(root)
  Component.onDestruction: ObjectsInUse.release(root)

  // Only delegates with an explicit identity expose this property, not Item.
  function _presentationIdentity(item: var): var {
    return item?.presentationIdentity;
  }

  function _warnInvalidIdentity(value): void {
    if (_identityWarned || value === null || value === undefined || PresentationIdentity.isValidExplicitIdentity(value))
      return;
    _identityWarned = true;
    Logger.w("MenuAnchor", "presentationIdentity must be a scalar or live QObject; plain JS snapshots are unsupported");
  }

  function request(item, requestedIdentity, physicalItem) {
    armed = false;
    _identityWarned = false;
    anchorItem = item;
    physicalAnchor = physicalItem === undefined ? item : physicalItem;
    const actualIdentity = _explicitIdentity ? _presentationIdentity(anchorItem) : undefined;
    identity = requestedIdentity === undefined ? actualIdentity : requestedIdentity;
    if (_explicitIdentity)
      _warnInvalidIdentity(actualIdentity);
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
