pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.Pipewire
import "../../Helpers/AudioStreamState.js" as AudioStreamState
import qs.Commons
import qs.Services.Media
import qs.Services.System

Singleton {
  id: root

  // Rate limiting for volume feedback (minimum 100ms between sounds)
  property var lastVolumeFeedbackTime: 0
  readonly property int minVolumeFeedbackInterval: 100

  // Track the last sink that produced volume feedback so we can suppress the
  // initial onVolumeChanged that fires on startup and device switches.
  property PwNode _lastFeedbackSink: null

  // Devices
  readonly property var sink: Pipewire.ready ? Pipewire.defaultAudioSink : null
  readonly property var source: validatedSource
  readonly property bool hasInput: !!source
  readonly property list<PwNode> sinks: deviceNodes.sinks
  readonly property list<PwNode> sources: deviceNodes.sources
  readonly property real maxVolume: Settings.data.audio.volumeOverdrive ? 1.5 : 1.0
  readonly property real epsilon: 0.005

  property bool wpctlAvailable: false

  // wpctl's view of the default devices; PipeWire node values can go stale.
  WpctlDevice {
    id: outputDevice
    label: "output"
    defaultTarget: "@DEFAULT_AUDIO_SINK@"
    available: root.wpctlAvailable
    node: root.sink
  }
  WpctlDevice {
    id: inputDevice
    label: "input"
    defaultTarget: "@DEFAULT_AUDIO_SOURCE@"
    available: root.wpctlAvailable
    node: root.source
  }

  signal volumeAtMaximum
  signal volumeAtMinimum

  function clampOutputVolume(vol: real): real {
    if (vol === undefined || isNaN(vol)) {
      return 0;
    }
    return Math.max(0, Math.min(root.maxVolume, vol));
  }

  function refreshWpctlOutputState(): void {
    outputDevice.refresh();
  }

  function refreshWpctlInputState(): void {
    inputDevice.refresh();
  }

  // Output volume (prefer wpctl state when available)
  readonly property real volume: {
    if (outputDevice.level !== null) {
      return clampOutputVolume(outputDevice.level.volume);
    }

    if (!sink?.audio) {
      return 0;
    }
    return clampOutputVolume(sink.audio.volume);
  }
  readonly property bool muted: {
    if (outputDevice.level !== null) {
      return outputDevice.level.muted;
    }
    return sink?.audio?.muted ?? true;
  }

  // Input volume (prefer wpctl state when available — matches set-volume % round-trip)
  readonly property real inputVolume: {
    if (inputDevice.level !== null) {
      return clampOutputVolume(inputDevice.level.volume);
    }
    if (!source?.audio) {
      return 0;
    }
    const vol = source.audio.volume;
    if (vol === undefined || isNaN(vol)) {
      return 0;
    }
    return Math.max(0, Math.min(root.maxVolume, vol));
  }
  readonly property bool inputMuted: {
    if (inputDevice.level !== null) {
      return inputDevice.level.muted;
    }
    return source?.audio?.muted ?? true;
  }

  // Allow callers to skip the next OSD notification when they are already
  // presenting volume state (e.g. the Audio Panel UI). We track this as a short
  // time window so suppression applies to every monitor, not just the first one
  // that receives the signal.
  property double outputOSDSuppressedUntilMs: 0
  property double inputOSDSuppressedUntilMs: 0

  function suppressOutputOSD(durationMs = 400) {
    const target = Date.now() + durationMs;
    outputOSDSuppressedUntilMs = Math.max(outputOSDSuppressedUntilMs, target);
  }

  function suppressInputOSD(durationMs = 400) {
    const target = Date.now() + durationMs;
    inputOSDSuppressedUntilMs = Math.max(inputOSDSuppressedUntilMs, target);
  }

  function consumeOutputOSDSuppression(): bool {
    return Date.now() < outputOSDSuppressedUntilMs;
  }

  function consumeInputOSDSuppression(): bool {
    return Date.now() < inputOSDSuppressedUntilMs;
  }

  readonly property real stepVolume: Settings.data.audio.volumeStep / 100.0

  // Filtered device nodes (non-stream sinks and sources)
  readonly property var deviceNodes: Pipewire.ready ? Pipewire.nodes.values.reduce((acc, node) => {
    if (!node.isStream) {
      // Filter out quickshell nodes (unlikely to be devices, but for consistency)
      const name = node.name || "";
      const mediaName = (node.properties && node.properties["media.name"]) || "";
      if (name === "quickshell" || mediaName === "quickshell") {
        return acc;
      }

      if (node.isSink) {
        acc.sinks.push(node);
      } else if (node.audio) {
        acc.sources.push(node);
      }
    }
    return acc;
  }, {
    "sources": [],
    "sinks": []
  }) : {
                                                        "sources": [],
                                                        "sinks": []
                                                      }

  // Validated source (ensures it's a proper audio source, not a sink)
  readonly property var validatedSource: {
    if (!Pipewire.ready) {
      return null;
    }
    const raw = Pipewire.defaultAudioSource;
    if (!raw || raw.isSink || !raw.audio) {
      return null;
    }
    // Optional: check type if available (type reflects media.class per docs)
    if (raw.type && typeof raw.type === "string" && !raw.type.startsWith("Audio/Source")) {
      return null;
    }
    return raw;
  }

  // Internal state for feedback loop prevention
  readonly property bool isSettingOutputVolume: _settingSinkVolume || outputDevice.settingVolume
  readonly property bool isSettingInputVolume: _settingSourceVolume || inputDevice.settingVolume
  property bool _settingSinkVolume: false
  property bool _settingSourceVolume: false

  // Bind default sink and source to ensure their properties are available
  PwObjectTracker {
    id: sinkTracker
    objects: root.sink ? [root.sink] : []
  }

  PwObjectTracker {
    id: sourceTracker
    objects: root.source ? [root.source] : []
  }

  // Track links to the default sink to find active streams
  PwNodeLinkTracker {
    id: sinkLinkTracker
  }

  onSinkChanged: {
    if (root.sink) {
      sinkLinkTracker.node = root.sink;
    }
  }

  // Track all streams globally to prevent binding loops for filtered out streams
  readonly property var streamNodes: Pipewire.ready ? Pipewire.nodes.values.filter(n => n && n.isStream) : []

  // Find application streams that are connected to the default sink
  readonly property var appStreams: {
    if (!Pipewire.ready || !root.sink) {
      return [];
    }

    var connectedStreamIds = {};
    var connectedStreams = [];

    // Use PwNodeLinkTracker to get properly bound link groups
    if (!sinkLinkTracker.linkGroups) {
      return [];
    }

    var linkGroupsCount = 0;
    if (sinkLinkTracker.linkGroups.length !== undefined) {
      linkGroupsCount = sinkLinkTracker.linkGroups.length;
    } else if (sinkLinkTracker.linkGroups.count !== undefined) {
      linkGroupsCount = sinkLinkTracker.linkGroups.count;
    } else {
      return [];
    }

    if (linkGroupsCount === 0) {
      return [];
    }

    var intermediateNodeIds = {};
    var nodesToCheck = [];

    for (var i = 0; i < linkGroupsCount; i++) {
      var linkGroup;
      if (sinkLinkTracker.linkGroups.get) {
        linkGroup = sinkLinkTracker.linkGroups.get(i);
      } else {
        linkGroup = sinkLinkTracker.linkGroups[i];
      }

      if (!linkGroup || !linkGroup.source) {
        continue;
      }

      var sourceNode = linkGroup.source;

      // Filter out quickshell
      const name = sourceNode.name || "";
      const mediaName = (sourceNode.properties && sourceNode.properties["media.name"]) || "";
      if (name === "quickshell" || mediaName === "quickshell") {
        continue;
      }

      // Filter out filter (intermediate) streams
      const isVirtual = (sourceNode.properties && sourceNode.properties["node.virtual"]) || "";
      // If it's an application stream node, add it directly
      if (sourceNode.isStream && sourceNode.audio && !isVirtual) {
        if (!connectedStreamIds[sourceNode.id]) {
          connectedStreamIds[sourceNode.id] = true;
          connectedStreams.push(sourceNode);
        }
      } else {
        // Not a stream - this is an intermediate node, track it
        intermediateNodeIds[sourceNode.id] = true;
        nodesToCheck.push(sourceNode);
      }
    }

    // If we found intermediate nodes, we need to find streams connected to them
    if (nodesToCheck.length > 0 || connectedStreams.length === 0) {
      try {
        var allNodes = Pipewire.nodes.values || [];

        // Find all stream nodes
        for (var j = 0; j < allNodes.length; j++) {
          var node = allNodes[j];
          if (!node || !node.isStream || !node.audio) {
            continue;
          }

          // Filter out quickshell
          const nodeName = node.name || "";
          const nodeMediaName = (node.properties && node.properties["media.name"]) || "";
          if (nodeName === "quickshell" || nodeMediaName === "quickshell") {
            continue;
          }

          // Filter out filter streams
          const nodeIsVirtual = (node.properties && node.properties["node.virtual"]) || "";
          if (nodeIsVirtual) {
            continue;
          }

          var streamId = node.id;
          if (connectedStreamIds[streamId]) {
            continue;
          }

          if (Object.keys(intermediateNodeIds).length > 0) {
            connectedStreamIds[streamId] = true;
            connectedStreams.push(node);
          } else if (connectedStreams.length === 0) {
            connectedStreamIds[streamId] = true;
            connectedStreams.push(node);
          }
        }
      } catch (e) {}
    }

    return connectedStreams;
  }

  // Bind all devices to ensure their properties are available
  PwObjectTracker {
    objects: [...root.sinks, ...root.sources]
  }

  // Volume and mute kept per live stream, by getAppKey(); see AudioStreamState.js.
  property var appVolumeOverrides: ({})
  readonly property var _streams: AudioStreamState.create()

  PwObjectTracker {
    objects: root.streamNodes
  }

  // PipeWire → override sync (skipped while we are applying our own overrides).
  Item {
    width: 0
    height: 0
    visible: false

    Repeater {
      model: root.appStreams

      delegate: Item {
        required property var modelData

        Connections {
          target: modelData?.audio ?? null

          function onVolumeChanged() {
            root._observeStream(modelData, "volume");
          }

          function onMutedChanged() {
            root._observeStream(modelData, "muted");
          }
        }
      }
    }
  }

  function getAppBaseKey(node): string {
    if (!node || !node.properties) {
      return "";
    }
    var props = node.properties;
    var base = "";
    var binary = props["application.process.binary"] || "";
    if (binary) {
      var parts = binary.split("/");
      base = parts[parts.length - 1].toLowerCase();
    }
    if (!base) {
      var appName = props["application.name"] || "";
      if (appName) {
        base = appName.toLowerCase();
      }
    }
    if (!base) {
      var appId = props["application.id"] || "";
      if (appId) {
        base = appId.toLowerCase();
      }
    }
    return base;
  }

  // Names one live stream; empty for a stream that is gone.
  function getAppKey(node): string {
    root._updateStreams();
    return root._streams.keyOf(node);
  }

  // An edit made in the panel. False when that stream is gone.
  function setPanelAppStreamVolume(node, volume: real): bool {
    return root._editStream(node, "volume", volume);
  }

  function setPanelAppStreamMuted(node, muted: bool): bool {
    return root._editStream(node, "muted", muted);
  }

  function getAppVolumeOverride(appKey: string) {
    return appKey ? (appVolumeOverrides[appKey] || null) : null;
  }

  function _updateStreams(): void {
    root._streams.update(root.streamNodes, root.appStreams, root.getAppBaseKey);
  }

  function _publishOverrides(): void {
    const overrides = root._streams.overrides();
    if (JSON.stringify(overrides) !== JSON.stringify(root.appVolumeOverrides))
      root.appVolumeOverrides = overrides;
  }

  function _editStream(node, field: string, value): bool {
    root._updateStreams();
    if (!node?.audio || !root._streams.edit(node, field, value))
      return false;
    root._writeStream(node, field, value);
    root._publishOverrides();
    return true;
  }

  function _observeStream(node, field: string): void {
    if (!node?.audio)
      return;
    root._updateStreams();
    if (root._streams.observe(node, field, node.audio[field]))
      root._publishOverrides();
  }

  function _writeStream(node, field: string, value): void {
    root._streams.write(node, field, () => node.audio[field] = value);
  }

  function _applyAppOverrides(): void {
    root._updateStreams();
    for (const node of root.appStreams) {
      if (!node?.audio)
        continue;
      const volume = root._streams.target(node, "volume");
      if (volume !== undefined && Math.abs(node.audio.volume - volume) > root.epsilon)
        root._writeStream(node, "volume", volume);
      const muted = root._streams.target(node, "muted");
      if (muted !== undefined && node.audio.muted !== muted)
        root._writeStream(node, "muted", muted);
    }
    root._publishOverrides();
  }

  Connections {
    target: root
    function onAppStreamsChanged() {
      _appOverrideTimer.restart();
    }
  }

  Timer {
    id: _appOverrideTimer
    interval: 50
    onTriggered: root._applyAppOverrides()
  }

  Timer {
    id: _appOverrideEnforcer
    interval: 1000
    running: Object.keys(root.appVolumeOverrides).length > 0 && root.appStreams.length > 0
    repeat: true
    onTriggered: root._applyAppOverrides()
  }

  Component.onCompleted: {
    wpctlAvailabilityProcess.running = true;
  }

  Timer {
    id: wpctlPollTimer
    // Safety net only; regular updates are event-driven from sink audio signals.
    interval: 20000
    running: root.wpctlAvailable
    repeat: true
    onTriggered: {
      root.refreshWpctlOutputState();
      root.refreshWpctlInputState();
    }
  }

  Process {
    id: wpctlAvailabilityProcess
    command: ["sh", "-c", "command -v wpctl"]
    running: false

    onExited: function (code) {
      root.wpctlAvailable = (code === 0);
    }
  }

  // Watch output device changes for clamping
  Connections {
    target: sink?.audio ?? null

    function onVolumeChanged() {
      root.refreshWpctlOutputState();

      // Ignore volume changes if we're the one setting it (to prevent feedback loop)
      if (root.isSettingOutputVolume) {
        return;
      }

      if (!root.sink?.audio) {
        return;
      }

      const vol = root.sink.audio.volume;
      if (vol === undefined || isNaN(vol)) {
        return;
      }

      if (root.sink !== root._lastFeedbackSink) {
        root._lastFeedbackSink = root.sink;
      } else {
        playVolumeFeedback(clampOutputVolume(vol));
      }

      // If volume exceeds max, clamp it (but only if we didn't just set it)
      if (vol > root.maxVolume) {
        root._settingSinkVolume = true;
        Qt.callLater(() => {
          if (root.sink?.audio && root.sink.audio.volume > root.maxVolume) {
            root.sink.audio.volume = root.maxVolume;
          }
          root._settingSinkVolume = false;
        });
      }
    }

    function onMutedChanged() {
      root.refreshWpctlOutputState();
    }
  }

  // Watch input device changes for clamping
  Connections {
    target: source?.audio ?? null

    function onVolumeChanged() {
      root.refreshWpctlInputState();

      // Ignore volume changes if we're the one setting it (to prevent feedback loop)
      if (root.isSettingInputVolume) {
        return;
      }

      if (!root.source?.audio) {
        return;
      }

      const vol = root.source.audio.volume;
      if (vol === undefined || isNaN(vol)) {
        return;
      }

      // If volume exceeds max, clamp it (but only if we didn't just set it)
      if (vol > root.maxVolume) {
        root._settingSourceVolume = true;
        Qt.callLater(() => {
          if (root.source?.audio && root.source.audio.volume > root.maxVolume) {
            root.source.audio.volume = root.maxVolume;
          }
          root._settingSourceVolume = false;
        });
      }
    }

    function onMutedChanged() {
      root.refreshWpctlInputState();
    }
  }

  // Output Control
  function increaseVolume() {
    if (!Pipewire.ready || (!sink?.audio && !wpctlAvailable)) {
      return;
    }
    if (volume >= root.maxVolume) {
      volumeAtMaximum();
      return;
    }
    setVolume(Math.min(root.maxVolume, volume + stepVolume));
  }

  function decreaseVolume() {
    if (!Pipewire.ready || (!sink?.audio && !wpctlAvailable)) {
      return;
    }
    if (volume <= 0) {
      volumeAtMinimum();
      return;
    }
    setVolume(Math.max(0, volume - stepVolume));
  }

  // The setters return false for a change that was refused: nothing was sent.
  function setVolume(newVolume: real): bool {
    return root.setDeviceVolume(newVolume, -1);
  }

  function setDeviceVolume(newVolume: real, deviceId: int): bool {
    if (deviceId >= 0 && sink?.id !== deviceId)
      return false;
    if (!Pipewire.ready || (!sink?.audio && !wpctlAvailable)) {
      Logger.w("AudioService", "No sink available or not ready");
      return false;
    }

    const clampedVolume = clampOutputVolume(newVolume);
    const delta = Math.abs(clampedVolume - volume);
    if (deviceId < 0 && delta < root.epsilon) {
      return true;
    }

    if (outputDevice.request({
                               volume: clampedVolume
                             })) {
      playVolumeFeedback(clampedVolume);
      return true;
    }

    if (!sink?.ready || !sink?.audio) {
      Logger.w("AudioService", "No sink available or not ready");
      return false;
    }

    // Set flag to prevent feedback loop, then set the actual volume
    _settingSinkVolume = true;
    sink.audio.muted = false;
    sink.audio.volume = clampedVolume;

    playVolumeFeedback(clampedVolume);

    // Clear flag after a short delay to allow external changes to be detected
    Qt.callLater(() => {
      _settingSinkVolume = false;
    });
    return true;
  }

  function setOutputMuted(muted: bool): bool {
    if (!Pipewire.ready || (!sink?.audio && !wpctlAvailable)) {
      Logger.w("AudioService", "No sink available or Pipewire not ready");
      return false;
    }

    if (outputDevice.request({
                               muted: muted
                             })) {
      return true;
    }

    if (!sink?.audio) {
      Logger.w("AudioService", "No sink available");
      return false;
    }

    sink.audio.muted = muted;
    return true;
  }

  function getOutputIcon() {
    if (muted) {
      return "volume-mute";
    }

    const clampedVolume = Math.max(0, Math.min(volume, root.maxVolume));

    // Show volume-x icon when volume is effectively 0% (within rounding threshold)
    if (clampedVolume < root.epsilon) {
      return "volume-x";
    }
    if (clampedVolume <= 0.5) {
      return "volume-low";
    }
    return "volume-high";
  }

  // Input Control
  function increaseInputVolume() {
    if (!Pipewire.ready || (!source?.audio && !wpctlAvailable)) {
      return;
    }
    if (inputVolume >= root.maxVolume) {
      return;
    }
    setInputVolume(Math.min(root.maxVolume, inputVolume + stepVolume));
  }

  function decreaseInputVolume() {
    if (!Pipewire.ready || (!source?.audio && !wpctlAvailable)) {
      return;
    }
    setInputVolume(Math.max(0, inputVolume - stepVolume));
  }

  function setInputVolume(newVolume: real): bool {
    return root.setDeviceInputVolume(newVolume, -1);
  }

  function setDeviceInputVolume(newVolume: real, deviceId: int): bool {
    if (deviceId >= 0 && source?.id !== deviceId)
      return false;
    if (!Pipewire.ready) {
      return false;
    }

    const clampedVolume = clampOutputVolume(newVolume);
    const delta = Math.abs(clampedVolume - inputVolume);
    if (deviceId < 0 && delta < root.epsilon) {
      return true;
    }

    if (inputDevice.request({
                              volume: clampedVolume
                            })) {
      return true;
    }

    if (!source?.ready || !source?.audio) {
      Logger.w("AudioService", "No source available or not ready");
      return false;
    }

    _settingSourceVolume = true;
    source.audio.muted = false;
    source.audio.volume = clampedVolume;

    Qt.callLater(() => {
      _settingSourceVolume = false;
    });
    return true;
  }

  function playVolumeFeedback(currentVolume: real) {
    if (!SoundService.multimediaAvailable) {
      return;
    }

    if (!Settings.data.audio.volumeFeedback) {
      return;
    }

    const now = Date.now();
    if (now - lastVolumeFeedbackTime < minVolumeFeedbackInterval) {
      return;
    }
    lastVolumeFeedbackTime = now;

    const feedbackVolume = currentVolume;
    const configuredSoundFile = Settings.data.audio.volumeFeedbackSoundFile;
    const soundFile = (configuredSoundFile && configuredSoundFile.trim() !== "") ? configuredSoundFile : "volume-change.wav";

    SoundService.playSound(soundFile, {
                             volume: feedbackVolume,
                             fallback: false,
                             repeat: false
                           });
  }

  function setInputMuted(muted: bool): bool {
    if (!Pipewire.ready) {
      Logger.w("AudioService", "Pipewire not ready");
      return false;
    }

    if (inputDevice.request({
                              muted: muted
                            })) {
      return true;
    }

    if (!source?.audio) {
      Logger.w("AudioService", "No source available");
      return false;
    }

    source.audio.muted = muted;
    return true;
  }

  function getInputIcon() {
    if (inputMuted || inputVolume <= Number.EPSILON) {
      return "microphone-mute";
    }
    return "microphone";
  }

  // Device Selection
  function setAudioSink(newSink: PwNode): void {
    if (!Pipewire.ready) {
      Logger.w("AudioService", "Pipewire not ready");
      return;
    }
    Pipewire.preferredDefaultAudioSink = newSink;
  }

  function setAudioSource(newSource: PwNode): void {
    if (!Pipewire.ready) {
      Logger.w("AudioService", "Pipewire not ready");
      return;
    }
    Pipewire.preferredDefaultAudioSource = newSource;
  }
}
