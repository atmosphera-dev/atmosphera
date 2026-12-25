import QtQuick
import "../../Helpers/WpctlVolume.js" as WpctlVolume
import "../../Helpers" as Helpers
import qs.Commons

// Volume and mute of one default device, read and written with wpctl. One write
// runs at a time; changes made meanwhile merge into one that follows it. A change
// belongs to the device that was the default when it was accepted, and still goes
// there when the default moves on. Every command is bounded, so a stalled one
// cannot hold back a newer change.
QtObject {
  id: root

  required property string label
  required property string defaultTarget
  required property bool available
  required property var node

  // The newest accepted change, else wpctl's last answer. Null when there is
  // neither: the node's own values are all there is to show.
  readonly property var level: _level
  readonly property bool settingVolume: WpctlVolume.changeFor(_unfinished, node ?? null)?.volume !== undefined

  property var _level: null
  property var _knownNode: null
  property var _queue: []
  property var _sending: null
  readonly property var _unfinished: _sending === null ? _queue : [_sending, ..._queue]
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

  // False when the change cannot be delivered: without wpctl, or when it would
  // have to wait while PipeWire does not say which device is the default. Nobody
  // could tell later which one it was made for.
  function request(change): bool {
    const device = node ?? null;
    if (!available || (device === null && _sending !== null))
      return false;
    _queue = WpctlVolume.enqueue(_queue, {
                                   node: device,
                                   id: device?.id ?? null,
                                   change: WpctlVolume.mergeChange(null, change)
                                 });
    _revision++;
    _level = Object.assign(_nodeLevel(), _level, WpctlVolume.changeFor(_queue, device));
    _sendNext();
    return true;
  }

  function refresh(): void {
    // The end of a write to this device reads the result.
    if (!available || WpctlVolume.changeFor(_unfinished, node ?? null) !== null)
      return;
    if (_reader.running) {
      _readAgain = true;
      return;
    }
    _readAgain = false;
    const revision = _revision;
    _reader.run(["wpctl", "get-volume", _target(node?.id ?? null)], result => {
      const current = revision === root._revision;
      if (current)
        root._level = result.success ? WpctlVolume.parseLevel(result.stdout) : null;
      if (!current || root._readAgain)
        root.refresh();
    });
  }

  function _target(id): string {
    return id === null ? defaultTarget : String(id);
  }

  function _nodeLevel() {
    return {
      volume: node?.audio?.volume ?? 0,
      muted: node?.audio?.muted ?? true
    };
  }

  // What is shown was about the previous device. Changes accepted for that one
  // stay on their way to it, and those for this one show again.
  function _startOver(): void {
    const change = WpctlVolume.changeFor(_unfinished, node ?? null);
    _level = change === null ? null : Object.assign(_nodeLevel(), change);
    _revision++;
    refresh();
  }

  // True when this work can no longer reach its device: a known one is gone, and
  // its id may already name another, or an unnamed default may be another by now.
  function _lost(work): bool {
    return work.id === null ? (node ?? null) !== null : work.node?.id !== work.id;
  }

  function _sendNext(): void {
    while (_sending === null && _queue.length > 0) {
      const work = _queue[0];
      if (_lost(work)) {
        _queue = _queue.slice(1);
        Logger.w("AudioService", "The " + label + " device went away before its change was made");
        continue;
      }
      _sending = work;
      _queue = _queue.slice(1);
      _runSteps(work, WpctlVolume.commands(_target(work.id), work.change));
    }
  }

  function _runSteps(work, steps): void {
    if (steps.length === 0) {
      _settle(work, "");
      return;
    }
    if (_lost(work)) {
      _settle(work, "the device went away");
      return;
    }
    _writer.run(steps[0], result => {
      if (result.success)
        root._runSteps(work, steps.slice(1));
      else
        root._settle(work, result.error);
    });
  }

  function _settle(work, error): void {
    if (error !== "") {
      Logger.w("AudioService", "wpctl did not change the default " + label + ":", error);
      // Nothing of it is known to have arrived, so a write that waits repeats it.
      const repeated = WpctlVolume.requeue(_queue, work);
      if (repeated !== null) {
        _queue = repeated;
      } else {
        _writeToNode(work);
        if (work.node === (node ?? null))
          _level = null;
      }
    }
    _sending = null;
    _sendNext();
    refresh();
  }

  // PipeWire's own way to the same device, for when wpctl does not work.
  function _writeToNode(work): void {
    const audio = _lost(work) ? null : work.node?.audio;
    if (!audio)
      return;
    if (work.change.muted !== undefined)
      audio.muted = work.change.muted;
    if (work.change.volume !== undefined)
      audio.volume = work.change.volume;
  }
}
