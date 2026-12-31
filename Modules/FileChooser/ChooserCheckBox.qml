import QtQuick
import QtQuick.Layouts
import "../../Helpers/ActivationKey.js" as ActivationKey
import qs.Commons
import qs.Widgets

FocusScope {
  id: root
  property string label: ""
  property string accessibleName: label
  property bool checked: false
  readonly property bool valueElided: false
  readonly property bool labelElided: labelText.truncated
  signal toggled(bool value)
  implicitWidth: content.implicitWidth
  implicitHeight: content.implicitHeight
  activeFocusOnTab: true
  Accessible.role: Accessible.CheckBox
  Accessible.name: accessibleName
  Accessible.checkable: true
  Accessible.checked: checked
  Accessible.onPressAction: root.activate()
  Accessible.onToggleAction: root.activate()
  Keys.onPressed: event => {
    if (ActivationKey.isActivation(event))
      root.activate();
  }
  function activate() {
    if (visible && enabled)
      toggled(!checked);
  }
  NInputGuard {
    target: root
  }
  function controlCenter(relativeTo) {
    return check.mapToItem(relativeTo, 0, check.height / 2).y;
  }
  RowLayout {
    id: content
    anchors.fill: parent
    spacing: Style.marginM
    NText {
      id: labelText
      Layout.fillWidth: true
      visible: root.label !== ""
      text: root.label
      pointSize: Style.fontSizeM
      font.weight: Style.fontWeightSemiBold
      elide: Text.ElideRight
      Accessible.ignored: true
    }
    NCheckbox {
      id: check
      Layout.fillWidth: false
      keyboardAccessible: false
      focusVisible: root.activeFocus
      checked: root.checked
    }
  }
  // One click target and accessible node, including the elided label.
  MouseArea {
    anchors.fill: parent
    cursorShape: Qt.PointingHandCursor
    onClicked: {
      root.forceActiveFocus();
      root.activate();
    }
  }
}
