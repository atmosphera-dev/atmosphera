import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Keyboard

ShellRoot {
  SettingsBootstrap {
    id: bootstrap
  }

  Loader {
    active: bootstrap.ready && Settings.isLoaded
    sourceComponent: Item {
      readonly property string initial: InputMethodBinds.conflictFor("Alt+A")
      readonly property string edited: InputMethodBinds.conflictFor("Alt+B")
      readonly property string created: InputMethodBinds.conflictFor("Alt+C")

      function report(combo, diagnostic) {
        if (diagnostic.includes(" is bound by "))
          console.log("BIND-WATCH: " + combo);
      }

      onInitialChanged: report("Alt+A", initial)
      onEditedChanged: report("Alt+B", edited)
      onCreatedChanged: report("Alt+C", created)
      Component.onCompleted: InputMethodBinds.init()
    }
  }
}
