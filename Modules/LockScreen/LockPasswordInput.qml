import QtQuick
import qs.Commons
import qs.Widgets

// Qt owns all editing. The panel renders the same editor's password state.
TextInput {
  id: root

  // LockContext in the locker, LockPreviewContext in the preview.
  required property var lockContext
  property bool ownsInput: true
  property bool countdownActive: false
  signal cancelCountdown

  // In the preview, Escape is left to the shortcut that closes it.
  function closesPreview(event): bool {
    const modifiers = Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier;
    return lockContext.preview === true && event.key === Qt.Key_Escape && !(event.modifiers & modifiers);
  }

  width: 0
  height: 0
  clip: true
  enabled: ownsInput && lockContext.passwordEditable
  echoMode: TextInput.Password
  passwordMaskDelay: 0

  onTextEdited: lockContext.passwordText = text
  Connections {
    target: root.lockContext
    function onPasswordTextChanged() {
      if (root.text !== root.lockContext.passwordText)
        root.text = root.lockContext.passwordText;
    }
  }
  Component.onCompleted: text = lockContext.passwordText

  NKeyOwner {
    scope: root
    input: root
    active: root.enabled
    keyString: event => Keybinds.getKeybindString(event)
    keyTable: [
      {
        kind: "preview",
        matches: event => root.closesPreview(event)
      },
      {
        kind: "editing",
        matches: event => Keybinds.lockEditingEvent(event)
      },
      {
        kind: "command",
        matches: event => (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !(event.modifiers & (Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)),
      run: () => root.lockContext.tryUnlock()
  },
      {
        kind: "command",
        matches: event => event.key === Qt.Key_Escape && root.selectionStart !== root.selectionEnd,
        run: () => root.deselect()
      },
      {
        kind: "command",
        matches: event => root.countdownActive && Keybinds.checkKey(event, "escape", Settings),
        run: () => root.cancelCountdown()
      },
      {
        kind: "command",
        matches: event => Keybinds.checkKey(event, "enter", Settings),
        run: () => root.lockContext.tryUnlock()
      }
    ]
  }
}
