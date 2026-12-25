import QtQuick
import "../../Helpers/WpctlVolume.js" as WpctlVolume
import "../../Helpers" as Helpers
import qs.Commons

// Volume and mute of one default device, read and written with wpctl. One write
// runs at a time; changes made meanwhile merge into one that follows it. Every
// command is bounded, so a stalled one cannot hold back a newer change.
QtObject {
  id: root

  required property string label
  required property string defaultTarget
  required property bool available
  required property var node

  // The newest accepted change, else wpctl's last answer. Null when there is
  // neither: the node's own values are all there is to show.
  readonly property var level: _level
  readonly property bool settingVolume: _sending?.change.volume !== undefined || _queued?.volume !== undefined

  property var _level: null
  property var _knownNode: null
  property var _queued: null
  property var _sending: null
  // A read started under an older revision is about a level that is gone.
  property int _revision: 0
  property bool _readAgain: false

  readonly property Helpers.BoundedProcess _reader: Helpers.BoundedProcess {
    limit: 5000
  }
  readonly property Helpers.BoundedProcess _writer: Helpers.BoundedProcess {
    limit: 5000
  }

  onAvailableChanged: _startOver()
  onNodeChanged: {
    if (node === _knownNode)
      return;
    _knownNode = node;
    _startOver();
  }

  // False when wpctl cannot be asked at all.
  function request(change): bool {
    if (!available)
      return false;
    _queued = WpctlVolume.mergeChange(_queued, change);
    _revision++;
    _level = Object.assign(_nodeLevel(), _level, _queued);
    _sendNext();
    return true;
  }

  function refresh(): void {
    // The end of a write reads the result.
    if (!available || _sending !== null || _queued !== null)
      return;
    if (_reader.running) {
      _readAgain = true;
      return;
    }
    _readAgain = false;
    const revision = _revision;
    _reader.run(["wpctl", "get-volume", _target()], result => {
      const current = revision === root._revision;
      if (current)
        root._level = result.success ? WpctlVolume.parseLevel(result.stdout) : null;
      if (!current || root._readAgain)
        root.refresh();
    });
  }

  function _target(): string {
    return node ? String(node.id) : defaultTarget;
  }

  function _nodeLevel() {
    return {
      volume: node?.audio?.volume ?? 0,
      muted: node?.audio?.muted ?? true
    };
  }

  // What is shown or still waiting was about the previous device. A write that
  // already runs names its own device and may finish.
  function _startOver(): void {
    _queued = null;
    _level = null;
    _revision++;
    refresh();
  }

  function _sendNext(): void {
    if (_sending !== null || _queued === null)
      return;
    const sending = {
      change: _queued,
      node: node
    };
    _sending = sending;
    _queued = null;
    _runSteps(sending, WpctlVolume.commands(_target(), sending.change));
  }

  function _runSteps(sending, steps): void {
    if (steps.length === 0) {
      _settle(sending, "");
      return;
    }
    _writer.run(steps[0], result => {
      if (result.success)
        root._runSteps(sending, steps.slice(1));
      else
        root._settle(sending, result.error);
    });
  }

  function _settle(sending, error): void {
    const current = sending.node === node;
    if (error !== "") {
      Logger.w("AudioService", "wpctl did not change the default " + label + ":", error);
      if (current && _queued !== null) {
        // Nothing of it is known to have arrived, so the next write repeats it.
        _queued = WpctlVolume.mergeChange(sending.change, _queued);
      } else {
        _writeToNode(sending);
        if (current)
          _level = null;
      }
    }
    _sending = null;
    if (_queued !== null)
      _sendNext();
    else
      refresh();
  }

  // PipeWire's own way to the same device, for when wpctl does not work.
  function _writeToNode(sending): void {
    const audio = sending.node?.audio;
    if (!audio)
      return;
    if (sending.change.muted !== undefined)
      audio.muted = sending.change.muted;
    if (sending.change.volume !== undefined)
      audio.volume = sending.change.volume;
  }
}
