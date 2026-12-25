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
        function increaseOutput(): void {
          AudioService.increaseVolume();
        }
        function refreshOutput(): void {
          AudioService.refreshWpctlOutputState();
        }
      }
    }
  }
}
