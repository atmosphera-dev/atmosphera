import QtQuick
import "ObjectsInUse.js" as ObjectsInUse

// Holds one demand while `wanted` is true and gives back exactly that one, at
// the latest when this object goes away. The owner says where demand is kept.
QtObject {
  id: root

  property bool wanted: false
  property string label: ""
  required property var acquire // label => receipt
  required property var release // receipt => void
  readonly property bool held: _held !== null

  property var _held: null
  property bool _alive: false

  onWantedChanged: reconcile()
  Component.onCompleted: {
    ObjectsInUse.hold(root);
    _alive = true;
    reconcile();
  }
  Component.onDestruction: {
    ObjectsInUse.release(root);
    _alive = false;
    reconcile();
  }

  function reconcile(): void {
    const wants = _alive && wanted;
    if (wants === held)
      return;
    if (!wants) {
      const ended = _held;
      _held = null;
      // Still being acquired: the acquiring call below gives it back.
      if (ended.receipt !== null)
        ended.release(ended.receipt);
      return;
    }
    const lease = {
      receipt: null,
      release: root.release
    };
    _held = lease;
    lease.receipt = acquire(label);
    // Acquiring may itself have ended the wish for it.
    if (_held !== lease)
      lease.release(lease.receipt);
  }
}
