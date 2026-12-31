import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../Helpers/ActivationKey.js" as ActivationKey
import qs.Commons

RowLayout {
  id: root

  // Public API
  property string label: ""
  property string description: ""
  property bool checked: false
  property bool hovering: false
  property color activeColor: AtmoColor.mPrimary
  property color activeOnColor: AtmoColor.mOnPrimary
  property int baseSize: root.defaultSize
  property real labelSize: Style.fontSizeL
  // False when a wrapper owns the focus stop and the accessible node.
  property bool keyboardAccessible: true
  // A compound control can own focus while this checkbox owns its drawing.
  property bool focusVisible: activeFocus

  readonly property int defaultSize: Style.baseWidgetSize * 0.7

  signal toggled(bool checked)
  signal entered
  signal exited

  Layout.fillWidth: true

  // Keyboard, assistive and pointer activation all ask the owner for the same change.
  function activate() {
    if (root.visible && root.enabled)
      root.toggled(!root.checked);
  }

  activeFocusOnTab: keyboardAccessible && visible && enabled
  Keys.enabled: keyboardAccessible && visible && enabled
  Keys.onPressed: event => {
    if (ActivationKey.isActivation(event))
      root.activate();
  }
  Accessible.ignored: !keyboardAccessible
  Accessible.role: Accessible.CheckBox
  Accessible.name: root.label
  Accessible.description: root.description
  Accessible.checkable: true
  Accessible.checked: root.checked
  Accessible.onPressAction: root.activate()
  Accessible.onToggleAction: root.activate()

  NLabel {
    label: root.label
    labelSize: root.labelSize
    description: root.description
    visible: root.label !== "" || root.description !== ""
  }

  // Spacer to push the checkbox to the far right
  Item {
    Layout.fillWidth: true
  }

  Rectangle {
    id: box

    opacity: enabled ? 1.0 : 0.6
    Layout.margins: Style.borderS
    implicitWidth: Style.toOdd(root.baseSize)
    implicitHeight: Style.toOdd(root.baseSize)
    radius: Style.iRadiusXS * (root.baseSize / root.defaultSize)
    color: root.checked ? root.activeColor : AtmoColor.mSurface
    border.color: root.focusVisible ? (root.checked ? root.activeOnColor : AtmoColor.mPrimary) : AtmoColor.mOutline
    border.width: root.focusVisible ? Style.borderM : Style.borderS

    Behavior on color {
      ColorAnimation {
        duration: Style.animationFast
      }
    }

    Behavior on border.color {
      ColorAnimation {
        duration: Style.animationFast
      }
    }

    AtmoIcon {
      visible: root.checked
      x: Style.pixelAlignCenter(parent.width, width)
      y: Style.pixelAlignCenter(parent.height, height)
      icon: Icon.check
      color: root.activeOnColor
      pointSize: Style.toOdd(root.baseSize * 0.5)
    }

    MouseArea {
      anchors.fill: parent
      cursorShape: Qt.PointingHandCursor
      hoverEnabled: true
      onEntered: {
        hovering = true;
        root.entered();
      }
      onExited: {
        hovering = false;
        root.exited();
      }
      onClicked: root.activate()
    }
  }
}
