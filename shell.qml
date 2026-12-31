// Directory preparation precedes all settings/service singleton construction.
//@ pragma ShellId app.atmosphera.Shell
//@ pragma Env QT_FFMPEG_DECODING_HW_DEVICE_TYPES=vaapi,vdpau
//@ pragma Env QT_FFMPEG_ENCODING_HW_DEVICE_TYPES=vaapi,vdpau
// Qt syncs its shader caches to disk while windows open and close, and the whole
// shell waits. This turns off both; the graphics driver keeps its own.
//@ pragma Env QT_DISABLE_SHADER_DISK_CACHE=1
import QtQuick
import Quickshell
import qs.Commons

ShellRoot {
  SettingsBootstrap {
    id: bootstrap
  }
  Loader {
    active: bootstrap.ready
    sourceComponent: Component {
      ShellSession {}
    }
  }
}
