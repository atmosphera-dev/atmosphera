import QtQuick
import Quickshell.Wayland
import qs.Services.Power

// Keeps the session awake through one window, and tells IdleInhibitorService
// whether that window is there to do it.
IdleInhibitor {
  id: root

  readonly property bool live: window?.backingWindowVisible ?? false

  enabled: IdleInhibitorService.isInhibited

  onLiveChanged: IdleInhibitorService.setInhibitorSurface(root, live)
  Component.onCompleted: IdleInhibitorService.setInhibitorSurface(root, live)
  Component.onDestruction: IdleInhibitorService.setInhibitorSurface(root, false)
}
