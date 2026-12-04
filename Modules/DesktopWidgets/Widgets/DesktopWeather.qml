import QtQuick
import QtQuick.Layouts
import Quickshell
import qs.Commons
import qs.Modules.DesktopWidgets
import qs.Services.Location
import qs.Services.Theming
import qs.Widgets

DraggableDesktopWidget {
  id: root

  required property PluginThemeSource.Values theme

  readonly property bool weatherReady: Settings.data.location.weatherEnabled && (LocationService.data.weather !== null)
  readonly property int currentWeatherCode: weatherReady ? LocationService.data.weather.current_weather.weathercode : 0
  readonly property real currentTemp: {
    if (!weatherReady)
      return 0;
    var temp = LocationService.data.weather.current_weather.temperature;
    if (Settings.data.location.useFahrenheit) {
      temp = LocationService.celsiusToFahrenheit(temp);
    }
    return Math.round(temp);
  }
  readonly property real todayMax: {
    if (!weatherReady || !LocationService.data.weather.daily || LocationService.data.weather.daily.temperature_2m_max.length === 0)
      return 0;
    var temp = LocationService.data.weather.daily.temperature_2m_max[0];
    if (Settings.data.location.useFahrenheit) {
      temp = LocationService.celsiusToFahrenheit(temp);
    }
    return Math.round(temp);
  }
  readonly property real todayMin: {
    if (!weatherReady || !LocationService.data.weather.daily || LocationService.data.weather.daily.temperature_2m_min.length === 0)
      return 0;
    var temp = LocationService.data.weather.daily.temperature_2m_min[0];
    if (Settings.data.location.useFahrenheit) {
      temp = LocationService.celsiusToFahrenheit(temp);
    }
    return Math.round(temp);
  }
  readonly property string tempUnit: Settings.data.location.useFahrenheit ? "F" : "C"
  readonly property string locationName: {
    const chunks = Settings.data.location.name.split(",");
    return chunks[0];
  }

  implicitWidth: Math.round(Math.max(240 * widgetScale, contentLayout.implicitWidth + root.theme.margin2M * widgetScale))
  implicitHeight: Math.round(64 * widgetScale + root.theme.margin2M * widgetScale)
  width: implicitWidth
  height: implicitHeight

  RowLayout {
    id: contentLayout
    anchors.fill: parent
    anchors.margins: Math.round(root.theme.marginM * widgetScale)
    spacing: Math.round(root.theme.marginM * widgetScale)
    z: 2

    Item {
      Layout.preferredWidth: Math.round(64 * widgetScale)
      Layout.preferredHeight: Math.round(64 * widgetScale)
      Layout.alignment: Qt.AlignVCenter

      AtmoIcon {
        visible: !LocationService.taliaWeatherMascotActive || !weatherReady
        anchors.centerIn: parent
        icon: weatherReady ? LocationService.weatherSymbolFromCode(currentWeatherCode) : (LocationService.locationConfigured ? "weather-cloud-off" : "map-pin-off")
        pointSize: Math.round(root.theme.fontSizeXXXL * 2 * widgetScale)
        color: weatherReady ? root.theme.mPrimary : root.theme.mOnSurfaceVariant
      }
      Loader {
        active: LocationService.taliaWeatherMascotActive && weatherReady
        anchors.fill: parent
        asynchronous: true
        sourceComponent: Component {
          Image {
            anchors.fill: parent
            fillMode: Image.PreserveAspectFit
            smooth: true
            mipmap: true
            asynchronous: true
            source: Qt.resolvedUrl(LocationService.taliaWeatherImageFromCode(currentWeatherCode))
          }
        }
      }
    }

    NText {
      text: weatherReady ? `${currentTemp}°${tempUnit}` : "--"
      pointSize: Math.round(root.theme.fontSizeXXXL * widgetScale)
      font.weight: root.theme.fontWeightBold
      color: root.theme.mOnSurface
    }

    ColumnLayout {
      Layout.fillWidth: true
      spacing: Math.round(root.theme.marginXXS * widgetScale)
      Layout.alignment: Qt.AlignVCenter

      NText {
        Layout.fillWidth: true
        text: locationName || I18n.tr("common.weather-no-location")
        pointSize: Math.round(root.theme.fontSizeS * widgetScale)
        font.weight: root.theme.fontWeightRegular
        color: root.theme.mOnSurfaceVariant
        elide: Text.ElideRight
        maximumLineCount: 1
        visible: !Settings.data.location.hideWeatherCityName
      }

      RowLayout {
        spacing: Math.round(root.theme.marginXS * widgetScale)
        visible: weatherReady && todayMax > 0 && todayMin > 0

        NText {
          text: "H:"
          pointSize: Math.round(root.theme.fontSizeXS * widgetScale)
          color: root.theme.mOnSurfaceVariant
        }
        NText {
          text: `${todayMax}°`
          pointSize: Math.round(root.theme.fontSizeXS * widgetScale)
          color: root.theme.mOnSurface
        }

        NText {
          text: "•"
          pointSize: Math.round(root.theme.fontSizeXXS * widgetScale)
          color: root.theme.mOnSurfaceVariant
          opacity: 0.5
        }

        NText {
          text: "L:"
          pointSize: Math.round(root.theme.fontSizeXS * widgetScale)
          color: root.theme.mOnSurfaceVariant
        }
        NText {
          text: `${todayMin}°`
          pointSize: Math.round(root.theme.fontSizeXS * widgetScale)
          color: root.theme.mOnSurfaceVariant
        }
      }
    }
  }
}
