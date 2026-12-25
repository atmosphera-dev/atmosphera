import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Media

ShellRoot {
  SettingsBootstrap {
    id: bootstrap
  }

  Loader {
    active: bootstrap.ready && Settings.isLoaded
    sourceComponent: Item {
      id: probe
      property var outputChanges: []
      property bool named: false

      // An input that PipeWire has not named yet, until `named` is set.
      WpctlDevice {
        id: unnamed
        label: "unnamed input"
        defaultTarget: "@DEFAULT_AUDIO_SOURCE@"
        available: true
        node: probe.named ? AudioService.source : null
      }

      function stream(id) {
        return AudioService.appStreams.find(node => node.id === id) ?? null;
      }

      Connections {
        target: AudioService
        function onVolumeChanged() {
          probe.outputChanges = probe.outputChanges.concat(AudioService.volume);
        }
      }

      IpcHandler {
        target: "audioWriteTest"

        function state(): string {
          return JSON.stringify({
                                  sink: AudioService.sink?.id ?? -1,
                                  source: AudioService.source?.id ?? -1,
                                  volume: AudioService.volume,
                                  muted: AudioService.muted,
                                  inputVolume: AudioService.inputVolume,
                                  inputMuted: AudioService.inputMuted,
                                  outputBusy: AudioService.isSettingOutputVolume,
                                  inputBusy: AudioService.isSettingInputVolume,
                                  available: AudioService.wpctlAvailable,
                                  changes: probe.outputChanges
                                });
        }

        // The setters' answer: "false" for a change that was refused.
        function setOutput(device: int, level: real): string {
          return String(AudioService.setDeviceVolume(level, device));
        }
        function setInput(device: int, level: real): string {
          return String(AudioService.setDeviceInputVolume(level, device));
        }
        function setDefaultOutput(level: real): string {
          return String(AudioService.setVolume(level));
        }
        function muteOutput(muted: bool): string {
          return String(AudioService.setOutputMuted(muted));
        }
        function muteInput(muted: bool): string {
          return String(AudioService.setInputMuted(muted));
        }
        function setUnnamed(level: real): string {
          return String(unnamed.request({
                                          volume: level
                                        }));
        }
        function muteUnnamed(muted: bool): string {
          return String(unnamed.request({
                                          muted: muted
                                        }));
        }
        function nameDevice(): void {
          probe.named = true;
        }
        function unnamedState(): string {
          return JSON.stringify({
                                  level: unnamed.level,
                                  busy: unnamed.settingVolume
                                });
        }
        function increaseOutput(): void {
          AudioService.increaseVolume();
        }
        function refreshOutput(): void {
          AudioService.refreshWpctlOutputState();
        }

        function streams(): string {
          return JSON.stringify(AudioService.appStreams.filter(node => node.ready).map(node => ({
            id: node.id,
            volume: node.audio.volume
          })));
        }
          function setStream(id: int, level: real): void {
          AudioService.setPanelAppStreamVolume(probe.stream(id), level);
        }
          function muteStream(id: int, muted: bool): void {
          AudioService.setPanelAppStreamMuted(probe.stream(id), muted);
        }
          // The periodic pass, without waiting for it.
          function enforceStreams(): void {
          AudioService._applyAppOverrides();
        }
        }
        }
        }
        }
