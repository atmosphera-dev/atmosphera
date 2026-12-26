import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Widgets

Rectangle {
  id: root

  property var screen
  property color selectedColor: "black"
  // A host that passes requestColor owns selectedColor: the control only asks for a color
  // and the host may refuse. Without it the control keeps the chosen color itself.
  property var requestColor: null

  signal colorSelected(color color)

  function submitColor(color: color): void {
    if (root.requestColor !== null) {
      root.requestColor(color);
    } else {
      root.selectedColor = color;
      root.colorSelected(color);
    }
  }

  Layout.margins: Style.borderS
  implicitWidth: 150
  implicitHeight: Math.round(Style.baseWidgetSize * 1.1)

  radius: Style.iRadiusM
  color: AtmoColor.mSurface
  border.color: AtmoColor.mOutline
  border.width: Style.borderS

  // Minimized Look
  MouseArea {
    anchors.fill: parent
    cursorShape: Qt.PointingHandCursor
    onClicked: {
      var dialog = Qt.createComponent("NColorPickerDialog.qml").createObject(root, {
                                                                               "selectedColor": selectedColor,
                                                                               "parent": Overlay.overlay,
                                                                               "screen": root.screen
                                                                             });
      dialog.colorSelected.connect(root.submitColor);

      dialog.open();
    }

    RowLayout {
      anchors.fill: parent
      anchors {
        leftMargin: Style.marginL
        rightMargin: Style.marginL
      }
      spacing: Style.marginS

      // Color preview circle
      Rectangle {
        Layout.preferredWidth: root.height * 0.6
        Layout.preferredHeight: root.height * 0.6
        radius: Math.min(Style.iRadiusL, Layout.preferredWidth / 2)
        color: root.selectedColor
        border.color: AtmoColor.mOutline
        border.width: Style.borderS
      }

      NText {
        text: root.selectedColor.toString().toUpperCase()
        family: Settings.data.ui.fontFixed
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignVCenter
      }

      AtmoIcon {
        icon: Icon.colorPicker
        color: AtmoColor.mOnSurfaceVariant
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignVCenter
      }
    }
  }
}
