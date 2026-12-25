import QtQuick
import Quickshell
import qs.Commons
import qs.Scripts.dev.fixtures
import qs.Services.Location
import qs.Services.UI

// Today's high and low as the real desktop weather widget shows them.
ShellRoot {
  id: root

  property Item widget: null

  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    // Created with its settings, as the desktop does
    sourceComponent: Loader {
      Component.onCompleted: setSource(Quickshell.shellDir + "/Modules/DesktopWidgets/Widgets/DesktopWeather.qml", {
                                         theme: DesktopWidgetRegistry.coreTheme,
                                         widgetData: {
                                           id: "Weather",
                                           showBackground: true,
                                           roundedCorners: true
                                         }
                                       })
      onLoaded: {
        root.widget = item;
        root.begin();
      }
    }
  }

  FixtureSteps {
    id: steps
  }

  function find(item: var, matches: var): var {
    if (matches(item))
      return item;
    for (const child of Array.from(item.children)) {
      const found = find(child, matches);
      if (found)
        return found;
    }
    return null;
  }

  function range(): string {
    const row = find(widget, item => item.text === "H:").parent;
    return row.visible ? Array.from(row.children).map(item => item.text).join(" ") : "hidden";
  }

  function forecast(high: var, low: var): var {
    return {
      current_weather: {
        temperature: 1,
        windspeed: 5,
        weathercode: 0,
        is_day: 1
      },
      daily: {
        time: ["2026-12-25"],
        weathercode: [3],
        temperature_2m_max: [high],
        temperature_2m_min: [low]
      }
    };
  }

  function rangeStep(name: string, high: var, low: var, fahrenheit: bool, expected: string): var {
    return {
      name: name,
      act: () => {
        Settings.data.location.useFahrenheit = fahrenheit;
        LocationService.data.weather = forecast(high, low);
      },
      until: () => LocationService.data.weather !== null && range() === expected,
      detail: range
    };
  }

  function begin(): void {
    steps.start([
                  {
                    name: "nothing to show without a forecast",
                    until: () => LocationService._cacheRead && range() === "hidden",
                    detail: range
                  },
                  rangeStep("above zero", 20, 10, false, "H: 20° • L: 10°"), rangeStep("a low below zero", 2, -4, false, "H: 2° • L: -4°"), rangeStep("exactly zero", 0, 0, false, "H: 0° • L: 0°"), rangeStep("both below zero", -1, -9, false, "H: -1° • L: -9°"), rangeStep("Fahrenheit around zero", -18, -20, true, "H: 0° • L: -4°"), rangeStep("an unknown low is not a temperature",
                                                                                                                                                                                                                                                                                                                                                      5, null, true,
                                                                                                                                                                                                                                                                                                                                                      "hidden")]);
  }
}
