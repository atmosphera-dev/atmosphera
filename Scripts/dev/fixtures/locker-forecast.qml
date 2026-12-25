import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.LockScreen
import qs.Services.Location

// The real lock screen panel while its weather comes and goes.
ShellRoot {
  id: root

  property bool started: false
  // The panel finds this in the lock screen around it.
  property var lockContext: null

  function forecast(days) {
    const daily = {
      time: [],
      weathercode: [],
      temperature_2m_max: [],
      temperature_2m_min: []
    };
    for (let day = 0; day < days; day++) {
      daily.time.push(`2026-12-${25 + day}`);
      daily.weathercode.push(3);
      daily.temperature_2m_max.push(20 + day);
      daily.temperature_2m_min.push(10 + day);
    }
    return {
      timezone_abbreviation: "GMT",
      current_weather: {
        temperature: 7,
        windspeed: 5,
        weathercode: 0,
        is_day: 1
      },
      current: {
        relativehumidity_2m: 40
      },
      daily: daily
    };
  }

  function texts(item) {
    let found = item.text !== undefined && String(item.text).includes("°") ? [String(item.text)] : [];
    for (const child of item.children)
      found = found.concat(texts(child));
    return found;
  }

  function show(name, weather) {
    console.info("FORECAST " + name);
    LocationService.data.weather = weather;
    console.info("SHOWN " + JSON.stringify([name, texts(panel.item)]));
  }

  function run() {
    if (started || !Settings.isLoaded || !I18n.isLoaded)
      return;
    started = true;
    console.info("FORECAST none yet");
    panel.active = true;
    console.info("SHOWN " + JSON.stringify(["none yet", texts(panel.item)]));
    show("one day", forecast(1));
    show("six days", forecast(6));
    show("gone", null);
    show("back", forecast(2));
    console.info("FORECAST DONE");
    Qt.quit();
  }

  Connections {
    target: Settings
    function onIsLoadedChanged() {
      root.run();
    }
  }
  Connections {
    target: I18n
    function onIsLoadedChanged() {
      root.run();
    }
  }
  Component.onCompleted: run()

  Item {
    width: 1280
    height: 720

    TextInput {
      id: password
    }

    Loader {
      id: panel
      anchors.fill: parent
      active: false
      sourceComponent: LockScreenPanel {
        passwordInput: password
        lockControl: null
        batteryIndicator: QtObject {
          property bool isReady: false
          property real percent: 0
          property bool charging: false
          property string icon: ""
        }
        keyboardLayout: QtObject {
          property string currentLayout: "Unknown"
        }
      }
    }
  }
}
