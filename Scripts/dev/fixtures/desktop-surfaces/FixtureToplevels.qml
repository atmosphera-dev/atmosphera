pragma Singleton

import QtQuick
import Quickshell

// ToplevelManager's interface over windows the case creates and moves.
Singleton {
  property var activeToplevel: null
  readonly property ScriptModel toplevels: ScriptModel {
    values: []
  }
}
