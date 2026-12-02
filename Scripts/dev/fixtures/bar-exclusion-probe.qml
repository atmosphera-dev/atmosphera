import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.MainScreen

ShellRoot {
  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    sourceComponent: AllScreens {}
  }

  Timer {
    running: Settings.isLoaded
    interval: 1500
    onTriggered: Qt.quit()
  }
}
