import QtQuick
import QtQuick.Layouts
import Quickshell
import qs.Commons
import qs.Services.Media
import qs.Widgets

// Audio controls card: output and input volume controls
NBox {
  id: root
  property var tooltipApi: null

  VolumeInput {
    id: outputVolume
    deviceId: AudioService.sink?.id ?? -1
    backendValue: AudioService.volume
    backendBusy: AudioService.isSettingOutputVolume
    onWriteRequested: (deviceId, value) => AudioService.setDeviceVolume(value, deviceId)
  }

  VolumeInput {
    id: inputVolume
    deviceId: AudioService.source?.id ?? -1
    backendValue: AudioService.inputVolume
    backendBusy: AudioService.isSettingInputVolume
    onWriteRequested: (deviceId, value) => AudioService.setDeviceInputVolume(value, deviceId)
  }

  RowLayout {
    anchors.fill: parent
    anchors.margins: Style.marginM
    spacing: Style.marginM

    // Output Volume Section
    ColumnLayout {
      spacing: Style.marginXXS
      Layout.fillWidth: true
      Layout.preferredWidth: 0
      opacity: AudioService.sink ? 1.0 : 0.5
      enabled: AudioService.sink

      // Output Volume Header
      RowLayout {
        Layout.fillWidth: true
        spacing: Style.marginXS

        AtmoIconButton {
          icon: AudioService.muted ? "volume-off" : "volume-high"
          baseSize: Style.baseWidgetSize * 0.5
          colorFg: AudioService.muted ? AtmoColor.mError : AtmoColor.mOnSurface
          colorBg: "transparent"
          colorBgHover: AtmoColor.mHover
          colorFgHover: AtmoColor.mOnHover
          onClicked: AudioService.setOutputMuted(!AudioService.muted)
        }

        NText {
          text: AudioService.sink ? AudioService.sink.description : "No output device"
          pointSize: Style.fontSizeXS
          color: AtmoColor.mOnSurfaceVariant
          elide: Text.ElideRight
          Layout.fillWidth: true
          Layout.preferredWidth: 0
        }
      }

      // Output Volume Slider
      NSlider {
        id: outputVolumeSlider
        tooltipApi: root.tooltipApi
        Layout.fillWidth: true
        from: 0
        to: Settings.data.audio.volumeOverdrive ? 1.5 : 1.0
        value: outputVolume.displayValue()
        stepSize: 0.01
        heightRatio: 0.5
        onMoved: outputVolume.move(value)
        onPressedChanged: outputVolume.setPressed(pressed)
        tooltipText: `${Math.round(outputVolume.value * 100)}%`
        tooltipDirection: "bottom"

        // MouseArea to handle wheel events when hovering over the slider
        MouseArea {
          anchors.fill: parent
          hoverEnabled: true
          acceptedButtons: Qt.NoButton
          propagateComposedEvents: true

          onWheel: wheel => {
            if (outputVolumeSlider.enabled && AudioService.sink) {
              const delta = wheel.angleDelta.y || wheel.angleDelta.x;
              const step = Settings.data.audio.volumeStep / 100.0; // Convert percentage to 0-1 range
              const increment = delta > 0 ? step : -step;
              const maxVolume = Settings.data.audio.volumeOverdrive ? 1.5 : 1.0;
              const newValue = Math.max(0, Math.min(maxVolume, outputVolume.value + increment));
              outputVolume.move(newValue);
            }
          }
        }
      }
    }

    // Input Volume Section
    ColumnLayout {
      spacing: Style.marginXXS
      Layout.fillWidth: true
      Layout.preferredWidth: 0
      opacity: AudioService.source ? 1.0 : 0.5
      enabled: AudioService.source

      // Input Volume Header
      RowLayout {
        Layout.fillWidth: true
        spacing: Style.marginXS

        AtmoIconButton {
          icon: AudioService.inputMuted ? "microphone-off" : "microphone"
          baseSize: Style.baseWidgetSize * 0.5
          colorFg: AudioService.inputMuted ? AtmoColor.mError : AtmoColor.mOnSurface
          colorBg: "transparent"
          colorBgHover: AtmoColor.mHover
          colorFgHover: AtmoColor.mOnHover
          onClicked: AudioService.setInputMuted(!AudioService.inputMuted)
        }

        NText {
          text: AudioService.source ? AudioService.source.description : "No input device"
          pointSize: Style.fontSizeXS
          color: AtmoColor.mOnSurfaceVariant
          elide: Text.ElideRight
          Layout.fillWidth: true
          Layout.preferredWidth: 0
        }
      }

      // Input Volume Slider
      NSlider {
        id: inputVolumeSlider
        tooltipApi: root.tooltipApi
        Layout.fillWidth: true
        from: 0
        to: Settings.data.audio.volumeOverdrive ? 1.5 : 1.0
        value: inputVolume.displayValue()
        stepSize: 0.01
        heightRatio: 0.5
        onMoved: inputVolume.move(value)
        onPressedChanged: inputVolume.setPressed(pressed)
        tooltipText: `${Math.round(inputVolume.value * 100)}%`
        tooltipDirection: "bottom"

        // MouseArea to handle wheel events when hovering over the slider
        MouseArea {
          anchors.fill: parent
          hoverEnabled: true
          acceptedButtons: Qt.NoButton
          propagateComposedEvents: true

          onWheel: wheel => {
            if (inputVolumeSlider.enabled && AudioService.source) {
              const delta = wheel.angleDelta.y || wheel.angleDelta.x;
              const step = Settings.data.audio.volumeStep / 100.0; // Convert percentage to 0-1 range
              const increment = delta > 0 ? step : -step;
              const maxVolume = Settings.data.audio.volumeOverdrive ? 1.5 : 1.0;
              const newValue = Math.max(0, Math.min(maxVolume, inputVolume.value + increment));
              inputVolume.move(newValue);
            }
          }
        }
      }
    }
  }
}
