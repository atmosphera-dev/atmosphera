import QtQuick
import "../../Helpers/WpctlVolume.js" as WpctlVolume
import "../../Helpers" as Helpers
import qs.Commons

// Volume and mute of one default device, read and written with wpctl. One write
// runs at a time; changes made meanwhile merge into one that follows it. A change
// belongs to the device that was the default when it was accepted, and still goes
// there when the default moves on. A mute goes first and stops a write in its way.
// Every command is bounded, so a stalled one cannot hold back a newer change.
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
  // `change` of the work being sent is what wpctl has not confirmed yet.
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
    _nameDevice();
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
                                   change: WpctlVolume.accept(change)
                                 });
    _revision++;
    _level = Object.assign(_nodeLevel(), _level, WpctlVolume.changeFor(_queue, device));
    if (_mustYield())
      _writer.stop("a mute goes first");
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

  // True when the device of this work is gone. Its id may already name another.
  function _lost(work): bool {
    return work.node !== null && work.node?.id !== work.id;
  }

  // Work accepted before PipeWire named its device belongs to that node from now on.
  function _nameDevice(): void {
    if (_sending !== null && _sending.node === null && _sending.id !== null && _sending.id === node?.id)
      _sending = Object.assign({}, _sending, {
                                 node: node
                               });
  }

  // A waiting mute doesn't wait for anything but another mute.
  function _mustYield(): bool {
    return _sending !== null && !WpctlVolume.mutes(_sending) && _queue.some(WpctlVolume.mutes);
  }

  function _sendNext(): void {
    while (_sending === null && _queue.length > 0) {
      const work = WpctlVolume.nextWork(_queue);
      _queue = _queue.filter(waiting => waiting !== work);
      if (_lost(work)) {
        Logger.w("AudioService", "The " + label + " device went away before its change was made");
        continue;
      }
      _sending = work;
      _runNextStep();
    }
  }

  function _runNextStep(): void {
    if (_sending.id === null) {
      _findDefault();
      return;
    }
    if (_mustYield()) {
      _yield();
      return;
    }
    const step = WpctlVolume.nextStep(String(_sending.id), _sending.change);
    if (step === null) {
      _settle("");
      return;
    }
    if (_lost(_sending)) {
      _settle("the device went away");
      return;
    }
    _writer.run(step.command, result => root._stepEnded(step.field, result));
  }

  // Without a node, wpctl says which device is the default. Every step then names
  // that one, so none can land on another default.
  function _findDefault(): void {
    _writer.run(["wpctl", "inspect", defaultTarget], result => {
      const id = result.success ? WpctlVolume.parseId(result.stdout) : null;
      if (id === null) {
        root._settle(result.error || "no default device");
        return;
      }
      root._sending = Object.assign({}, root._sending, {
                                      id: id
                                    });
      root._nameDevice();
      root._runNextStep();
    });
  }

  function _stepEnded(field, result): void {
    if (result.success) {
      _sending = Object.assign({}, _sending, {
                                 change: WpctlVolume.without(_sending.change, field)
                               });
      _runNextStep();
    } else if (_mustYield()) {
      _yield();
    } else {
      _settle(result.error);
    }
  }

  function _yield(): void {
    _queue = WpctlVolume.putBack(_queue, _sending);
    _sending = null;
    _sendNext();
  }

  function _settle(error): void {
    const work = _sending;
    if (error !== "") {
      Logger.w("AudioService", "wpctl did not change the default " + label + ":", error);
      // A write that waits for the same device repeats what is not confirmed.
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
