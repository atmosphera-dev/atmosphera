import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Widgets

ColumnLayout {
  id: root

  anchors.centerIn: parent
  width: Math.round(Math.max(parent.width * 0.5, 420))

  // As high as the step until the logo has its largest size, then in its middle
  ColumnLayout {
    spacing: Style.marginXL

    // The logo takes the height that the text leaves, and pulses within it. Its picture
    // has the largest size and is drawn smaller, so it is loaded once.
    Item {
      id: logo
      property real pulse: 1
      Layout.fillWidth: true
      Layout.fillHeight: true
      Layout.minimumHeight: Math.round(120 * Style.uiScaleRatio)
      Layout.preferredHeight: Layout.minimumHeight
      Layout.maximumHeight: 2 * Layout.minimumHeight

      AtmoLogo {
        anchors.centerIn: parent
        size: logo.Layout.maximumHeight
        scale: logo.height / size * logo.pulse
      }

      SequentialAnimation on pulse {
        running: true
        loops: Animation.Infinite
        NumberAnimation {
          from: 1 / 1.05
          to: 1
          duration: 2000
          easing.type: Easing.InOutQuad
        }
        NumberAnimation {
          from: 1
          to: 1 / 1.05
          duration: 2000
          easing.type: Easing.InOutQuad
        }
      }
    }

    // Welcome text
    ColumnLayout {
      Layout.fillWidth: true
      Layout.alignment: Qt.AlignHCenter
      spacing: Style.marginM

      NText {
        text: I18n.tr("setup.welcome-title")
        pointSize: Style.fontSizeXXL * 1.4
        font.weight: Style.fontWeightBold
        color: AtmoColor.mOnSurface
        Layout.fillWidth: true
        horizontalAlignment: Text.AlignHCenter
      }

      NText {
        text: I18n.tr("setup.welcome-subtitle")
        pointSize: Style.fontSizeL
        color: AtmoColor.mOnSurfaceVariant
        Layout.fillWidth: true
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
      }

      Rectangle {
        Layout.fillWidth: true
        Layout.topMargin: Style.marginL
        Layout.preferredHeight: childrenRect.height + Style.margin2M
        color: AtmoColor.mSurfaceVariant
        radius: Style.radiusL

        NText {
          anchors.centerIn: parent
          width: parent.width - Style.margin2L
          text: I18n.tr("common.privacy-no-telemetry") + "\n" + I18n.tr("common.feedback-use-github")
          pointSize: Style.fontSizeM
          color: AtmoColor.mOnSurfaceVariant
          horizontalAlignment: Text.AlignHCenter
          wrapMode: Text.WordWrap
        }
      }
    }
  }
}
