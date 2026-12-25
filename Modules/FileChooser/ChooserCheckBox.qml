import QtQuick
import "../../Helpers/ActivationKey.js" as ActivationKey
import qs.Commons
import qs.Widgets

FocusScope {
  id: root
  property string label: ""
  property string accessibleName: label
  property bool checked: false
  readonly property bool valueElided: false
  signal toggled(bool value)
  implicitWidth: check.implicitWidth
  implicitHeight: check.implicitHeight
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
  NCheckbox {
    id: check
    anchors.fill: parent
    keyboardAccessible: false
    label: root.label
    labelSize: Style.fontSizeM
    checked: root.checked
    onToggled: value => root.toggled(value)
  }
  Rectangle {
    anchors.fill: parent
    color: "transparent"
    radius: Style.iRadiusS
    border.width: root.activeFocus ? Style.borderM : 0
    border.color: AtmoColor.mPrimary
  }
}
