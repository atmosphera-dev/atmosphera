import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Widgets

ColumnLayout {
  id: root
  property var feedback: null
  spacing: Style.marginL
  width: parent.width

  function lockConflicts(bindings) {
    const conflicts = bindings.filter(key => Keybinds.lockEditingBinding(key));
    return conflicts.length ? I18n.tr("panels.general.lock-keys-inactive", {
                                        "keys": conflicts.join(", ")
                                      }) : "";
  }

  // Keybinds section
  NLabel {
    label: I18n.tr("panels.general.keybinds-title")
    description: I18n.tr("panels.general.keybinds-description") + "\n" + I18n.tr("panels.general.launcher-keys-description") + "\n" + I18n.tr("panels.general.lock-keys-description")
    Layout.fillWidth: true
  }

  NKeybindRecorder {
    feedback: root.feedback
    Layout.fillWidth: true
    label: I18n.tr("panels.general.keybinds-up")
    currentKeybinds: Settings.data.general.keybinds.keyUp
    defaultKeybind: "Up"
    settingsPath: "general.keybinds.keyUp"
    onKeybindsChanged: newKeybinds => Settings.data.general.keybinds.keyUp = newKeybinds
  }

  NKeybindRecorder {
    feedback: root.feedback
    Layout.fillWidth: true
    label: I18n.tr("panels.general.keybinds-down")
    currentKeybinds: Settings.data.general.keybinds.keyDown
    defaultKeybind: "Down"
    settingsPath: "general.keybinds.keyDown"
    onKeybindsChanged: newKeybinds => Settings.data.general.keybinds.keyDown = newKeybinds
  }

  NKeybindRecorder {
    feedback: root.feedback
    Layout.fillWidth: true
    label: I18n.tr("panels.general.keybinds-left")
    currentKeybinds: Settings.data.general.keybinds.keyLeft
    defaultKeybind: "Left"
    settingsPath: "general.keybinds.keyLeft"
    onKeybindsChanged: newKeybinds => Settings.data.general.keybinds.keyLeft = newKeybinds
  }

  NKeybindRecorder {
    feedback: root.feedback
    Layout.fillWidth: true
    label: I18n.tr("panels.general.keybinds-right")
    currentKeybinds: Settings.data.general.keybinds.keyRight
    defaultKeybind: "Right"
    settingsPath: "general.keybinds.keyRight"
    onKeybindsChanged: newKeybinds => Settings.data.general.keybinds.keyRight = newKeybinds
  }

  NKeybindRecorder {
    feedback: root.feedback
    Layout.fillWidth: true
    label: I18n.tr("panels.general.keybinds-enter")
    description: root.lockConflicts(currentKeybinds)
    currentKeybinds: Settings.data.general.keybinds.keyEnter
    defaultKeybind: "Return"
    settingsPath: "general.keybinds.keyEnter"
    onKeybindsChanged: newKeybinds => Settings.data.general.keybinds.keyEnter = newKeybinds
  }

  NKeybindRecorder {
    feedback: root.feedback
    Layout.fillWidth: true
    label: I18n.tr("panels.general.keybinds-escape")
    description: root.lockConflicts(currentKeybinds)
    currentKeybinds: Settings.data.general.keybinds.keyEscape
    defaultKeybind: "Esc"
    settingsPath: "general.keybinds.keyEscape"
    onKeybindsChanged: newKeybinds => Settings.data.general.keybinds.keyEscape = newKeybinds
  }

  NKeybindRecorder {
    feedback: root.feedback
    Layout.fillWidth: true
    label: I18n.tr("panels.general.keybinds-remove")
    currentKeybinds: Settings.data.general.keybinds.keyRemove
    defaultKeybind: "Shift+Del"
    settingsPath: "general.keybinds.keyRemove"
    onKeybindsChanged: newKeybinds => Settings.data.general.keybinds.keyRemove = newKeybinds
  }
}
