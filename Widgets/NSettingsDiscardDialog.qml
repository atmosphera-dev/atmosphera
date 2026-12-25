import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Widgets

Popup {
  id: root
  modal: true
  focus: true
  closePolicy: Popup.NoAutoClose
  anchors.centerIn: parent
  width: Math.min(400 * Style.uiScaleRatio, parent.width * 0.9)
  padding: Style.marginL
  signal discard
  signal keepEditing

  property bool _deciding: false

  // Nothing decides before the dialog is fully open. The owner closes it from its
  // handler; a second key or click while that runs, or after it closed, is not
  // another decision.
  function decide(decision) {
    if (!opened || _deciding)
      return;
    _deciding = true;
    try {
      decision();
    } finally {
      _deciding = false;
    }
  }

  // The question borrows the focus. Left to itself, Qt would hand it to a control
  // behind the editor, because the editors don't claim focus as popups.
  property Item _returnFocus: null

  function returnFocus() {
    const item = _returnFocus;
    _returnFocus = null;
    if (item && item.visible && item.enabled)
      item.forceActiveFocus();
  }

  // Before Qt moves the focus into the dialog: it goes to the button focused last,
  // which would be Discard when the question was answered that way before.
  onAboutToShow: {
    _returnFocus = parent.Window.activeFocusItem;
    cancelButton.focus = true;
  }
  onClosed: returnFocus()

  background: Rectangle {
    color: AtmoColor.mSurface
    radius: Style.radiusS
    border.color: AtmoColor.mOutline
    border.width: Style.borderS
  }

  contentItem: ColumnLayout {
    id: content
    spacing: Style.marginL
    NInputGuard {
      target: content
    }
    Keys.onEscapePressed: event => {
      event.accepted = true;
      if (!event.isAutoRepeat)
        root.decide(root.keepEditing);
    }
    NText {
      text: I18n.tr("common.discard-changes")
      wrapMode: Text.WordWrap
      Layout.fillWidth: true
    }
    RowLayout {
      Layout.fillWidth: true
      Item {
        Layout.fillWidth: true
      }
      NButton {
        id: cancelButton
        keyboardAccessible: true
        focusBorderColor: AtmoColor.mOnPrimary
        text: I18n.tr("common.cancel")
        onClicked: root.decide(root.keepEditing)
      }
      NButton {
        keyboardAccessible: true
        focusBorderColor: AtmoColor.mOnPrimary
        text: I18n.tr("common.discard")
        onClicked: root.decide(root.discard)
      }
    }
  }
}
