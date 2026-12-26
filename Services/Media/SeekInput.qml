import QtQuick
import "../../Helpers/ObjectsInUse.js" as ObjectsInUse

// Turns one slider's input into a seek that stays with the track it started on.
// The owner supplies the player's side; when that ends the seek, what is left of
// the gesture moves nothing and the slider shows playback again.
QtObject {
  id: root

  required property real playbackRatio
  required property var activeSeek
  // False once the slider is gone from view.
  required property bool available
  required property var begin // () => seek
  required property var send // (seek, ratio) => void
  required property var end // (seek, ratio) => void
  required property var cancel // seek => void
  required property var seekOnce // ratio => void

  readonly property bool seeking: _seek !== null && _seek === activeSeek

  property var _seek: null
  property bool _pressed: false
  property real _ratio: 0
  property real _sentRatio: 0
  property int _displayRevision: 0

  function displayValue() {
    // The thumb has already moved when input is ignored, so its binding must
    // run again even though the ratio stayed the same.
    void root._displayRevision;
    return root.seeking ? root._ratio : root.playbackRatio;
  }

  function clampRatio(value) {
    return Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0;
  }

  function setPressed(pressed, value) {
    root._pressed = pressed;
    if (pressed) {
      root._ratio = root.clampRatio(value);
      root._seek = root.begin();
      root._send();
      return;
    }
    debounce.stop();
    if (root.seeking)
      root.end(root._seek, root.clampRatio(value));
    root._seek = null;
    root._displayRevision++;
  }

  function move(value) {
    if (root.seeking) {
      root._ratio = root.clampRatio(value);
      debounce.restart();
    } else if (root._pressed) {
      root._displayRevision++;
    } else {
      root.seekOnce(root.clampRatio(value));
    }
  }

  function drop() {
    debounce.stop();
    const seek = root._seek;
    root._seek = null;
    if (seek !== null)
      root.cancel(seek);
  }

  function _send() {
    if (!root.seeking)
      return;
    root._sentRatio = root._ratio;
    root.send(root._seek, root._ratio);
  }

  onAvailableChanged: {
    if (!root.available)
      root.drop();
  }
  Component.onCompleted: ObjectsInUse.hold(root)
  Component.onDestruction: {
    ObjectsInUse.release(root);
    root.drop();
  }

  readonly property Timer _debounce: Timer {
    id: debounce
    interval: 75
    repeat: false
    onTriggered: {
      if (Math.abs(root._ratio - root._sentRatio) >= 0.01)
        root._send();
    }
  }
}
