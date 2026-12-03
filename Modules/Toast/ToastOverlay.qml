pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Widgets

Variants {
  id: root
  readonly property var preferredScreens: Quickshell.screens.filter(screen => Settings.data.notifications.monitors.includes(screen.name))
  model: Quickshell.screens

  delegate: ToastScreen {
    required property ShellScreen modelData
    screen: modelData
    notificationsOutput: root.includesNotificationScreen(modelData)
  }

  function includesNotificationScreen(screen): bool {
    return preferredScreens.length === 0 || preferredScreens.includes(screen);
  }
}
