import QtQuick
import qs.Commons
import qs.Widgets

Item {
  property alias text: label.text
  property alias color: label.color
  property alias font: label.font
  // Every group owns the same tool-button-height row, even without an action.
  implicitHeight: Math.max(label.implicitHeight, actionMeasure.implicitHeight)
  implicitWidth: label.implicitWidth
  NText {
    id: label
    anchors.fill: parent
    pointSize: Style.fontSizeS
    color: AtmoColor.mOnSurfaceVariant
    font.weight: Style.fontWeightSemiBold
    elide: Text.ElideRight
  }
  ChooserButton {
    id: actionMeasure
    icon: Icon.add
    visible: false
    Accessible.ignored: true
  }
}
