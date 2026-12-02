import QtQuick
import Quickshell

Item {
  id: root
  property var pluginApi: null
  required property ShellScreen screen
  required property string widgetId
  required property string section
  required property int sectionWidgetIndex
  required property int sectionWidgetsCount

  readonly property var observedLayout: pluginApi?.layoutFor ? pluginApi.layoutFor(root) : null
  property var layoutAtCompletion: null
  readonly property alias capsule: pillBody
  readonly property alias hitArea: pointerArea
  readonly property string hoverSide: observedLayout?.tooltipDirection ?? ""
  readonly property real pointSize: observedLayout?.barFontSize ?? 0
  implicitWidth: pillBody.width
  implicitHeight: pillBody.height

  Rectangle {
    id: pillBody
    anchors.centerIn: parent
    width: (root.observedLayout?.capsuleHeight ?? 0) + (root.observedLayout?.barIsVertical ? 0 : 10)
    height: (root.observedLayout?.capsuleHeight ?? 0) + (root.observedLayout?.barIsVertical ? 10 : 0)
    radius: (root.observedLayout?.capsuleHeight ?? 0) / 2
    border.width: root.observedLayout?.capsuleBorderWidth ?? 0
  }
  MouseArea {
    id: pointerArea
    anchors.fill: parent
    hoverEnabled: true
  }
  Component.onCompleted: layoutAtCompletion = observedLayout
}
