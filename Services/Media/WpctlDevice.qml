import QtQuick
import "../../Helpers/WpctlVolume.js" as WpctlVolume
import "../../Helpers" as Helpers
import qs.Commons

// Volume and mute of one default device, read and written with wpctl. Each of the
// two has a writer of its own, so neither waits for the other. Every command is
// bounded, so a stalled one cannot hold back a newer change.
QtObject {
  id: root

  required property string label
  required property string defaultTarget
  required property bool available
  required property var node

  // wpctl's last answer under the accepted changes that are still on their way.
  // Null when there is neither: the node's own values are all there is to show.
  readonly property var level: WpctlVolume.shownLevel(_read, _nodeLevel(), {
                                                        volume: _volume.pending,
                                                        muted: _mute.pending
                                                      })
  readonly property bool settingVolume: _volume.pending !== undefined

  property var _read: null
  property var _knownNode: null
  // A read started under an older revision is about a level that is gone.
  property int _revision: 0
  property bool _readAgain: false

  readonly property Helpers.BoundedProcess _reader: Helpers.BoundedProcess {
    limit: 5000
  }
  readonly property WpctlLane _mute: WpctlLane {
    label: root.label
    field: "muted"
    defaultTarget: root.defaultTarget
    node: root.node
    onEnding: (work, confirmed) => root._noteEnd(work, "muted", confirmed)
    onEnded: root.refresh()
  }
  readonly property WpctlLane _volume: WpctlLane {
    label: root.label
    field: "volume"
    defaultTarget: root.defaultTarget
    node: root.node
    onEnding: (work, confirmed) => root._noteEnd(work, "volume", confirmed)
    onEnded: root.refresh()
  }

  onAvailableChanged: _startOver()
  onNodeChanged: {
    if (node === _knownNode)
      return;
    _knownNode = node;
    _startOver();
  }

  // False when the change cannot be delivered: without wpctl, or when any of it
  // but a mute would have to wait while PipeWire does not say which device is the
  // default. Nobody could tell later which one it was made for.
  function request(change): bool {
    if (!available)
      return false;
    const device = node ?? null;
    const accepted = WpctlVolume.accept(change, _mute.works, device);
    if (device === null && ((accepted.volume !== undefined && _volume.busy) || (accepted.muted === false && _mute.busy)))
      return false;
    if (accepted.muted !== undefined)
      _mute.send(accepted.muted);
    if (accepted.volume !== undefined)
      _volume.send(accepted.volume);
    return true;
  }

  function refresh(): void {
    // With both on their way there is nothing to learn; their end reads again.
    if (!available || (_mute.pending !== undefined && _volume.pending !== undefined))
      return;
    if (_reader.running) {
      _readAgain = true;
      return;
    }
    _readAgain = false;
    const revision = _revision;
    _reader.run(["wpctl", "get-volume", node ? String(node.id) : defaultTarget], result => {
      const current = revision === root._revision;
      if (current)
        root._read = result.success ? WpctlVolume.parseLevel(result.stdout) : null;
      if (!current || root._readAgain)
        root.refresh();
    });
  }

  function _nodeLevel() {
    return {
      volume: node?.audio?.volume ?? 0,
      muted: node?.audio?.muted ?? true
    };
  }

  // What was read is about the previous device. Changes accepted for that one stay
  // on their way to it, and those for this one show again.
  function _startOver(): void {
    _read = null;
    _revision++;
    refresh();
  }

  // A confirmed value is as good as read. After anything else only the node's own
  // values are left, until the device is read again.
  function _noteEnd(work, field, confirmed): void {
    _revision++;
    if (work.node !== (node ?? null))
      return;
    _read = confirmed ? Object.assign({}, _read ?? _nodeLevel(), {
                                        [field]: work.value
                                      }) : null;
  }
}
