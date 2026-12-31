// Directory and session cache preparation precede settings, services and windows.
//@ pragma ShellId app.atmosphera.Shell
//@ pragma Env QT_FFMPEG_DECODING_HW_DEVICE_TYPES=vaapi,vdpau
//@ pragma Env QT_FFMPEG_ENCODING_HW_DEVICE_TYPES=vaapi,vdpau
// Qt collects garbage in slices of 5 ms. One that ends while a component is being created can
// clear functions and values of an object in use. With 0, each collection runs to its end.
//@ pragma Env QV4_GC_TIMELIMIT=0
import QtQuick
import Quickshell
import qs.Commons

ShellRoot {
  SettingsBootstrap {
    id: bootstrap
  }
  SessionCacheLink {
    id: cacheLink
  }
  Loader {
    active: bootstrap.ready && cacheLink.ready
    sourceComponent: Component {
      ShellSession {}
    }
  }
}
