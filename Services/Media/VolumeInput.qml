import QtQuick
import "../../Helpers/ObjectsInUse.js" as ObjectsInUse

// Only user input can queue a write. The active device and the backend value
// are observed inputs, so a backend change cannot echo back as a write.
QtObject {
  id: root

  required property int deviceId
  required property real backendValue
  required property bool backendBusy
  readonly property real value: _pending === null ? backendValue : _pending.value
  readonly property bool armed: flushTimer.running
  signal writeRequested(int deviceId, real value)

  property var _pending: null
  property bool _waitingForBackend: false
  property bool _pressed: false
  property int _gestureDevice: -1
  property int _displayRevision: 0

  Component.onCompleted: ObjectsInUse.hold(root)
  Component.onDestruction: ObjectsInUse.release(root)

  function reconcile(pending, activeDevice, currentValue) {
    if (pending === null || pending.deviceId !== activeDevice || (!pending.needsWrite && pending.value === currentValue))
      return null;
    return pending.value;
  }

  function displayValue() {
    // Re-evaluate the thumb's binding after a rejected gesture even when the
    // backend value is unchanged. Qt Quick has already moved the thumb.
    void root._displayRevision;
    return root.value;
  }

  function move(value) {
    if (root.deviceId < 0 || (root._pressed && root._gestureDevice !== root.deviceId) || !Number.isFinite(value)) {
      root._displayRevision++;
      return;
    }
    root._pending = {
      deviceId: root.deviceId,
      value: value,
      needsWrite: root.backendBusy || root._pending?.needsWrite === true
    };
    if (!flushTimer.running && !root._waitingForBackend)
      flushTimer.start();
  }

  function setPressed(pressed) {
    root._pressed = pressed;
    if (pressed)
      root._gestureDevice = root.deviceId;
    else
      root._flush();
  }

  function cancel() {
    flushTimer.stop();
    root._pending = null;
    root._waitingForBackend = false;
  }

  function _flush() {
    flushTimer.stop();
    const pending = root._pending;
    if (pending !== null && root.backendBusy) {
      root._waitingForBackend = true;
      pending.needsWrite = true;
      return;
    }
    const next = root.reconcile(pending, root.deviceId, root.backendValue);
    root.cancel();
    if (next !== null)
      root.writeRequested(pending.deviceId, next);
  }

  function _flushWhenReady() {
    if (root._waitingForBackend && !root.backendBusy)
      root._flush();
  }

  onDeviceIdChanged: {
    root._gestureDevice = -1;
    root.cancel();
  }
  // Let the backend's exit handler finish its own reconciliation first.
  onBackendBusyChanged: {
    if (root.backendBusy && root._pending !== null)
      root._pending.needsWrite = true;
    else if (!root.backendBusy && root._waitingForBackend)
      Qt.callLater(root._flushWhenReady);
  }

  readonly property Timer _flushTimer: Timer {
    id: flushTimer
    interval: 100
    repeat: false
    onTriggered: root._flush()
  }
}
