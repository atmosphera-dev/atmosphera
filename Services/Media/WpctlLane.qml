import QtQuick
import "../../Helpers/WpctlVolume.js" as WpctlVolume
import "../../Helpers" as Helpers
import qs.Commons

// Sends one field, "muted" or "volume", of the default device with wpctl. A value
// belongs to the device that was the default when it was accepted, and still goes
// there when the default moves on. A mute never waits: it stops what is running.
QtObject {
  id: root

  required property string label
  required property string field
  required property string defaultTarget
  required property var node

  readonly property bool busy: _sending !== null
  readonly property var works: _sending === null ? _queue : [_sending, ..._queue]
  // The newest value on its way to the present device, or undefined.
  readonly property var pending: WpctlVolume.valueFor(works, node ?? null)

  // Before the value of this work stops being pending, and after that.
  signal ending(var work, bool confirmed)
  signal ended

  property var _queue: []
  property var _sending: null

  readonly property Helpers.BoundedProcess _writer: Helpers.BoundedProcess {
    limit: 5000
  }

  function send(value): void {
    const device = node ?? null;
    _queue = WpctlVolume.enqueue(_queue, {
                                   node: device,
                                   id: device?.id ?? null,
                                   value: value
                                 });
    if (value === true && busy)
      _writer.stop("a newer mute goes first");
    _sendNext();
  }

  // True when the device of this work is gone. Its id may already name another.
  function _lost(work): bool {
    return work.id !== null && work.node?.id !== work.id;
  }

  function _sendNext(): void {
    while (_sending === null && _queue.length > 0) {
      const work = WpctlVolume.nextWork(_queue);
      if (_lost(work)) {
        Logger.w("AudioService", "The " + label + " device went away before its change was made");
        _queue = _queue.filter(waiting => waiting !== work);
        continue;
      }
      _sending = work;
      _queue = _queue.filter(waiting => waiting !== work);
      const target = work.id === null ? defaultTarget : String(work.id);
      _writer.run(WpctlVolume.command(target, field, work.value), result => root._end(work, result));
    }
  }

  function _end(work, result): void {
    const outcome = WpctlVolume.outcome(result);
    if (outcome !== "confirmed") {
      Logger.w("AudioService", "wpctl did not change the default " + label + " (" + field + "):", result.error);
      // A newer value for the same device replaces this one.
      if (WpctlVolume.valueFor(_queue, work.node) === undefined) {
        const next = WpctlVolume.recovery(work, outcome);
        if (next.throughPipeWire)
          _writeToNode(work);
        if (next.again)
          _queue = _queue.concat([Object.assign({}, work, {
                                                  retry: true
                                                })]);
        else if (work.value === true && outcome === "unknown")
          Logger.w("AudioService", "Gave up muting the " + label + " device with wpctl");
      }
    }
    root.ending(work, outcome === "confirmed");
    _sending = null;
    _sendNext();
    root.ended();
  }

  // PipeWire's own way to the same device, for when wpctl does not work.
  function _writeToNode(work): void {
    const audio = _lost(work) ? null : work.node?.audio;
    if (audio)
      audio[field] = work.value;
  }
}
