import QtQuick
import QtQuick.Layouts
import Quickshell
import "../../Helpers" as Helpers
import qs.Commons
import qs.Services.Hardware
import qs.Widgets

// Brightness control card for the ControlCenter
NBox {
  id: root
  property var tooltipApi: null

  Layout.fillWidth: true
  clip: true

  // The output this card is on
  required property ShellScreen screen
  readonly property var brightnessMonitor: screen ? BrightnessService.getMonitorForScreen(screen) : null

  readonly property Helpers.BrightnessControl brightnessControl: Helpers.BrightnessControl {
    monitor: root.brightnessMonitor
    interval: 100
    threshold: 0.009
  }

  RowLayout {
    anchors.fill: parent
    anchors.margins: Style.marginM
    spacing: Style.marginM

    // Brightness Section
    ColumnLayout {
      spacing: Style.marginXXS
      Layout.fillWidth: true
      Layout.preferredWidth: 0
      opacity: brightnessMonitor && brightnessMonitor.brightnessControlAvailable ? 1.0 : 0.5
      enabled: brightnessMonitor && brightnessMonitor.brightnessControlAvailable

      // Brightness Header
      RowLayout {
        Layout.fillWidth: true
        spacing: Style.marginXS

        AtmoIconButton {
          icon: {
            if (!brightnessMonitor)
              return "brightness-low";
            const brightness = brightnessMonitor.brightness || 0;
            if (brightness <= 0.001)
              return "sun-off";
            return brightness <= 0.5 ? "brightness-low" : "brightness-high";
          }
          baseSize: Style.baseWidgetSize * 0.5
          colorFg: AtmoColor.mOnSurface
          colorBg: "transparent"
          colorBgHover: AtmoColor.mHover
          colorFgHover: AtmoColor.mOnHover
        }

        NText {
          text: brightnessMonitor ? I18n.tr("common.brightness") : "No display"
          pointSize: Style.fontSizeXS
          color: AtmoColor.mOnSurfaceVariant
          elide: Text.ElideRight
          Layout.fillWidth: true
          Layout.preferredWidth: 0
        }

        NText {
          text: brightnessMonitor ? Math.round(brightnessControl.value * 100) + "%" : "N/A"
          pointSize: Style.fontSizeXS
          color: AtmoColor.mOnSurfaceVariant
          opacity: brightnessMonitor && brightnessMonitor.brightnessControlAvailable ? 1.0 : 0.5
        }
      }

      // Brightness Slider
      NSlider {
        id: brightnessSlider
        tooltipApi: root.tooltipApi
        Layout.fillWidth: true
        from: 0
        to: 1
        value: brightnessControl.value
        stepSize: 0.01
        heightRatio: 0.5
        onMoved: brightnessControl.edit(value)
        onPressedChanged: brightnessControl.press(pressed)
        tooltipText: `${Math.round(brightnessControl.value * 100)}%`
        tooltipDirection: "bottom"

        // MouseArea to handle wheel events when hovering over the slider
        MouseArea {
          anchors.fill: parent
          hoverEnabled: true
          acceptedButtons: Qt.NoButton
          propagateComposedEvents: true

          onWheel: wheel => {
            if (brightnessSlider.enabled && brightnessMonitor && brightnessMonitor.brightnessControlAvailable) {
              const delta = wheel.angleDelta.y || wheel.angleDelta.x;
              const step = Settings.data.brightness.brightnessStep / 100.0; // Convert percentage to 0-1 range
              brightnessControl.step(delta > 0 ? step : -step);
            }
          }
        }
      }
    }
  }
}
