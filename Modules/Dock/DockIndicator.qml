pragma ComponentBehavior: Bound

import QtQuick
import "../../Helpers/DockModel.js" as DockModel
import qs.Commons
import qs.Widgets

// The mark of a running app: one dot, a dot per window, or their number.
Item {
  id: root

  // From DockModel.indicatorStyle().
  property string style: ""
  property bool vertical: false
  property int iconSize: 0
  property int windowCount: 0
  // The active window's place among them, -1 when the app isn't in front.
  property int focusedIndex: -1

  readonly property int dotSize: Math.max(2, Math.round(iconSize * 0.1))

  implicitWidth: mark.implicitWidth
  implicitHeight: mark.implicitHeight

  Loader {
    id: mark
    active: root.style !== ""
    sourceComponent: root.style === "number" ? number : dots
  }

  Component {
    id: number
    Rectangle {
      radius: Style.radiusS
      color: Qt.alpha(AtmoColor.mSurface, 0.9)
      border.color: Qt.alpha(AtmoColor.mOutline, 0.7)
      border.width: Style.borderS
      implicitWidth: Math.max(14, label.implicitWidth + Style.marginXS)
      implicitHeight: Math.max(10, label.implicitHeight + 2)

      NText {
        id: label
        anchors.centerIn: parent
        text: root.focusedIndex >= 0 ? (root.focusedIndex + 1) + "/" + root.windowCount : root.windowCount.toString()
        pointSize: Style.fontSizeXS
        color: root.focusedIndex >= 0 ? AtmoColor.mPrimary : AtmoColor.mOnSurfaceVariant
      }
    }
  }

  Component {
    id: dots
    Grid {
      id: row
      readonly property bool single: root.style === "single"
      readonly property var window: single ? DockModel.visibleDots(1, 0, 1) : DockModel.visibleDots(root.windowCount, root.focusedIndex, 5)
      columns: root.vertical ? 1 : Math.max(1, window.count)
      spacing: Math.max(1, Math.round(root.dotSize * 0.7))

      Repeater {
        model: row.window.count
        delegate: Item {
          id: slot
          required property int index
          readonly property bool focused: root.focusedIndex >= 0 && (row.single || row.window.first + index === root.focusedIndex)
          // A smaller dot at an end stands for the windows beyond it.
          readonly property bool more: !focused && ((index === 0 && row.window.before) || (index === row.window.count - 1 && row.window.after))
          implicitWidth: root.dotSize
          implicitHeight: root.dotSize

          Rectangle {
            anchors.centerIn: parent
            width: slot.more ? Math.max(2, Math.round(root.dotSize * 0.72)) : root.dotSize
            height: width
            radius: width / 2
            color: slot.focused ? AtmoColor.mPrimary : row.single ? AtmoColor.mOnSurfaceVariant : Qt.alpha(AtmoColor.mOutline, 0.9)
            opacity: slot.more ? 0.55 : 1.0
          }
        }
      }
    }
  }
}
