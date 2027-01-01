import QtQuick
import QtQuick.Layouts
import qs.Commons

// Presentation only. The consumer owns input, focus and tooltip capabilities.
Item {
  id: root

  property var icon: ""
  property string text: ""
  property bool selected: false
  property bool hovered: false
  property bool expanded: true
  readonly property bool filled: selected || hovered
  property color _foreground: selected ? AtmoColor.mOnPrimary : hovered ? AtmoColor.mOnHover : AtmoColor.mOnSurface
  readonly property color foreground: _foreground
  readonly property font font: label.font
  readonly property real inset: Style.marginS
  readonly property bool truncated: label.truncated
  implicitHeight: row.implicitHeight + Style.margin2XS
  implicitWidth: row.implicitWidth + inset * 2

  Behavior on _foreground {
    enabled: !AtmoColor.isTransitioning
    ColorAnimation {
      duration: Style.animationFast
      easing.type: Easing.InOutQuad
    }
  }

  Rectangle {
    anchors.fill: parent
    radius: Style.iRadiusS
    color: root.selected ? AtmoColor.mPrimary : root.hovered ? AtmoColor.mHover : "transparent"

    Behavior on color {
      enabled: !AtmoColor.isTransitioning
      ColorAnimation {
        duration: Style.animationFast
        easing.type: Easing.InOutQuad
      }
    }
  }

  RowLayout {
    id: row
    anchors.fill: parent
    anchors.leftMargin: root.inset
    anchors.rightMargin: root.inset
    spacing: Style.marginM

    AtmoIcon {
      icon: root.icon
      color: root.foreground
      pointSize: Style.fontSizeXL
      Layout.alignment: Qt.AlignVCenter
    }

    NText {
      id: label
      text: root.text
      color: root.foreground
      pointSize: Style.fontSizeM
      font.weight: Style.fontWeightSemiBold
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignVCenter
      visible: root.expanded
      opacity: root.expanded ? 1.0 : 0.0

      Behavior on opacity {
        NumberAnimation {
          duration: Style.animationFast
          easing.type: Easing.InOutQuad
        }
      }
    }
  }
}
