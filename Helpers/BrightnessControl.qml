import QtQuick

// The value a brightness slider shows, and the requests it makes. It follows
// the monitor's own brightness, so any reading shows, zero included. Only an
// edit by the user sends a request, and only to the monitor it was made on.
QtObject {
  id: root

  property var monitor: null
  property int interval: 120
  property real threshold: 0.005

  readonly property bool available: monitor?.brightnessControlAvailable ?? false
  readonly property real value: _pressed || _edit ? _shown : (monitor?.brightness ?? 0)
  readonly property int _epoch: monitor?.backendEpoch ?? 0

  property bool _pressed: false
  property var _edit: null
  property real _shown: 0

  readonly property Timer _debounce: Timer {
    interval: root.interval
    onTriggered: root._send()
  }

  // Holding the slider keeps it still under the user; it requests nothing.
  function press(pressed): void {
    if (pressed && !_pressed)
      _shown = value;
    _pressed = pressed;
  }

  function edit(newValue): void {
    if (!available)
      return;
    _shown = newValue;
    _edit = {
      monitor: monitor,
      epoch: _epoch,
      value: newValue
    };
    _debounce.restart();
  }

  // Steps add up from the value shown, also before the last one was sent.
  function step(change: real): void {
    edit(Math.max(0, Math.min(1, value + change)));
  }

  function reset(): void {
    _debounce.stop();
    _edit = null;
    _pressed = false;
  }

  function _send(): void {
    const edit = _edit;
    if (edit && available && edit.monitor === monitor && edit.epoch === _epoch && Math.abs(edit.value - monitor.brightness) >= threshold)
      monitor.setBrightness(edit.value);
    // Sending may lead to a newer edit; that one keeps its own turn.
    if (_edit === edit)
      _edit = null;
  }

  onMonitorChanged: reset()
  onAvailableChanged: reset()
  on_EpochChanged: reset()
}
