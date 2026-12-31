import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Widgets

// NTextInput fixes its focused border to mSecondary. This local presentation
// uses the same shell typography/spacing with the chooser's single accent.
ColumnLayout {
  id: root
  property string label: ""
  property string accessibleName: label
  property real fontSize: Style.fontSizeM
  property alias text: field.text
  property alias inputItem: field
  property alias placeholderText: field.placeholderText
  property alias readOnly: field.readOnly
  property var icon: ""
  property Component trailingContent: null
  readonly property real trailingWidth: trailing.active ? trailing.width : 0
  readonly property real fieldHeight: field.implicitHeight
  signal accepted
  signal textEdited
  signal keyPressed(var event)
  signal editingStarted
  spacing: Style.marginS
  function fieldGeometry(relativeTo) {
    var rect = field.mapToItem(relativeTo, 0, 0, field.width, field.height);
    return {
      x: rect.x,
      y: rect.y,
      width: rect.width,
      height: rect.height,
      textLeft: rect.x + field.leftPadding,
      textRight: rect.x + field.width - field.rightPadding,
      trailingLeft: rect.x + trailing.x,
      trailingRight: rect.x + trailing.x + trailingWidth
    };
  }
  NText {
    visible: root.label !== ""
    text: root.label
    pointSize: Style.fontSizeS
    color: AtmoColor.mOnSurfaceVariant
  }
  NText {
    id: typography
    visible: false
    pointSize: root.fontSize
  }
  TextField {
    id: field
    Layout.fillWidth: true
    Layout.fillHeight: true
    implicitHeight: Style.baseWidgetSize * 1.25 * Style.uiScaleRatio
    color: AtmoColor.mOnSurface
    placeholderTextColor: AtmoColor.mOnSurfaceVariant
    font: typography.font
    leftPadding: root.icon !== "" ? height : Style.marginL
    rightPadding: root.trailingWidth > 0 ? root.trailingWidth + Style.margin2L : Style.marginL
    selectByMouse: true
    persistentSelection: true
    Accessible.name: root.accessibleName
    onAccepted: root.accepted()
    onTextEdited: root.textEdited()
    onActiveFocusChanged: if (activeFocus)
                            root.editingStarted()
    Keys.onPressed: event => {
      event.accepted = false;
      root.keyPressed(event);
    }
    AtmoIcon {
      visible: root.icon !== ""
      anchors.left: parent.left
      anchors.verticalCenter: parent.verticalCenter
      width: parent.height
      height: width
      icon: root.icon
      pointSize: Style.fontSizeM
      color: AtmoColor.mOnSurfaceVariant
    }
    Loader {
      id: trailing
      anchors.right: parent.right
      anchors.rightMargin: Style.marginL
      anchors.verticalCenter: parent.verticalCenter
      height: parent.height
      active: root.trailingContent !== null
      sourceComponent: root.trailingContent
    }
    background: Rectangle {
      color: AtmoColor.mSurface
      radius: Style.iRadiusS
      border.width: field.activeFocus ? Style.borderM : Style.borderS
      border.color: field.activeFocus ? AtmoColor.mPrimary : AtmoColor.mOutline
    }
  }
}
