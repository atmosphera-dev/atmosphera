import QtQuick
import qs.Commons
import qs.Widgets

// The name shown beside an icon. Its height and largest width don't depend on
// the text, so a surface can keep room for any name.
Rectangle {
  id: root

  property alias text: label.text
  readonly property int maximumWidth: Math.round(Style.baseWidgetSize * 10 * Style.uiScaleRatio)

  implicitWidth: Math.min(maximumWidth, Math.ceil(label.implicitWidth) + Style.margin2M)
  implicitHeight: Math.round(Style.baseWidgetSize * Style.uiScaleRatio)
  radius: Math.min(Style.radiusS, height / 2)
  color: AtmoColor.mSurface
  border.color: AtmoColor.mOutline
  border.width: Style.borderS

  NText {
    id: label
    anchors.fill: parent
    anchors.leftMargin: Style.marginM
    anchors.rightMargin: Style.marginM
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
    pointSize: Style.fontSizeS
    color: AtmoColor.mOnSurface
    elide: Text.ElideRight
    wrapMode: Text.NoWrap
  }
}
