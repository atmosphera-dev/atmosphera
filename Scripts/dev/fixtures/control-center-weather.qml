import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.MainScreen
import qs.Scripts.dev.fixtures
import qs.Services.Location
import qs.Services.UI

// The real Control Center while its weather card changes height.
ShellRoot {
  id: root

  property real before: 0

  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    sourceComponent: AllScreens {}
    onLoaded: root.begin()
  }

  FixtureSteps {
    id: steps
  }

  function panel(): var {
    return PanelService.getPanel("controlCenterPanel", Quickshell.screens[0], false);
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

  function weatherCard(): var {
    return find(panel(), item => "forecastDays" in item);
  }

  // The profile card stays; the column around it holds every card.
  function rows(): var {
    const column = find(panel(), item => "uptimeText" in item).parent.parent;
    return Array.from(column.children).filter(row => row.visible && row.height > 0).sort((a, b) => a.y - b.y);
  }

  function near(actual: real, expected: real): bool {
    return Math.abs(actual - expected) <= 1.5;
  }

  function problems(): var {
    const found = [], cards = rows(), weather = weatherCard();
    if (weather && !near(weather.height, weather.implicitHeight))
      found.push("weather card is " + weather.height + " high, its content needs " + weather.implicitHeight);
    for (let i = 1; i < cards.length; i++) {
      const gap = cards[i].y - cards[i - 1].y - cards[i - 1].height;
      if (!near(gap, Style.marginL))
        found.push("gap of " + gap + " before card " + i);
    }
    const last = cards[cards.length - 1];
    const needed = last.y + last.height + 2 * Style.marginL;
    if (!near(panel().panelRegion.targetHeight, needed))
      found.push("panel is " + panel().panelRegion.targetHeight + " high, its cards need " + needed);
    return found;
  }

  function forecast(days: int): var {
    const dates = Array.from({
                               length: days
                             }, (_, day) => `2026-12-${20 + day}`);
    return {
      timezone_abbreviation: "GMT",
      current_weather: {
        temperature: 7,
        windspeed: 5,
        weathercode: 0,
        is_day: 1
      },
      daily: {
        time: dates,
        weathercode: dates.map(() => 3),
        temperature_2m_max: dates.map(() => 2),
        temperature_2m_min: dates.map(() => -4)
      }
    };
  }

  function height(): real {
    return weatherCard()?.implicitHeight ?? 0;
  }

  // What the change did to the card's own height, and whether everything followed
  function changeStep(name: string, act: var, changed: var): var {
    return {
      name: name,
      act: () => {
        before = height();
        act();
      },
      until: () => changed() && problems().length === 0,
      detail: () => [before, height(), problems()]
  };
  }

    function begin(): void {
    steps.start([
    {
    name: "the panel and the location service are there",
    until: () => panel() && LocationService._cacheRead
  },
    changeStep("opens without a forecast", () => panel().open(), () => panel().isPanelVisible && weatherCard() !== null), changeStep("a forecast makes the card and the panel higher", () => LocationService.data.weather = forecast(6), () => height() > before), changeStep("so does a larger font", () => Settings.data.ui.fontDefaultScale = 1.5, () => height()
    > before), changeStep("both shrink when the forecast goes", () => LocationService.data.weather = null, () => height() < before), changeStep("turning weather off leaves no room for it", () => Settings.data.location.weatherEnabled = false, () => weatherCard() === null), changeStep("turning it on makes room again", ()
    => Settings.data.location.weatherEnabled = true, () => weatherCard() !== null)]);
  }
  }
