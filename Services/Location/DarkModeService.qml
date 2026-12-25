pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/SolarSchedule.js" as Schedule
import qs.Commons

Singleton {
  id: root

  // What the schedule last asked for, null while there is no schedule. A new
  // forecast for the same place leaves a mode the user chose since then alone.
  property var _scheduledMode: null

  Connections {
    target: LocationService.data
    function onWeatherChanged() {
      root.placeChanged();
    }
  }

  // The place itself decides while there is no forecast
  Connections {
    target: LocationService
    function onCoordinatesReadyChanged() {
      root.placeChanged();
    }
    function onStableLatitudeChanged() {
      Qt.callLater(root.placeChanged);
    }
    function onStableLongitudeChanged() {
      Qt.callLater(root.placeChanged);
    }
  }

  Connections {
    target: Settings.data.colorSchemes
    function onSchedulingModeChanged() {
      root.update();
    }
    function onManualSunriseChanged() {
      root.manualTimesChanged();
    }
    function onManualSunsetChanged() {
      root.manualTimesChanged();
    }
  }

  Connections {
    target: Time
    function onResumed() {
      Logger.i("DarkModeService", "System resumed - re-evaluating dark mode");
      resumeRetryTimer.restart();
      root.update();
    }
  }

  Timer {
    id: timer
    onTriggered: root.reconcile()
  }

  Timer {
    id: resumeRetryTimer
    interval: 2000
    repeat: false
    onTriggered: {
      Logger.i("DarkModeService", "Resume retry - re-evaluating dark mode again");
      root.update();
    }
  }

  function init() {
    Logger.i("DarkModeService", "Service started");
    root.update();
  }

  // Applies the schedule even where the user chose another mode since
  function update() {
    _scheduledMode = null;
    reconcile();
  }

  function manualTimesChanged() {
    if (Settings.data.colorSchemes.schedulingMode === "manual")
      update();
  }

  function placeChanged() {
    if (Settings.data.colorSchemes.schedulingMode === "location")
      reconcile();
  }

  function scheduledChanges(now) {
    switch (Settings.data.colorSchemes.schedulingMode) {
    case "manual":
      return Schedule.manualChanges(Settings.data.colorSchemes.manualSunrise, Settings.data.colorSchemes.manualSunset, now);
    case "location":
      return LocationService.coordinatesReady ? Schedule.placeChanges(LocationService.data.weather, LocationService.stableLatitude, LocationService.stableLongitude, now) : [];
    default:
      return [];
    }
  }

  // The only place that sets the mode or the timer. It always starts from the
  // schedule and the clock as they are now, so nothing planned earlier can act.
  function reconcile() {
    const now = Date.now();
    const found = Schedule.at(scheduledChanges(now), now);
    const current = found.current, next = found.next;

    timer.stop();
    if (next) {
      timer.interval = Schedule.delayUntil(next.time, now);
      timer.start();
      Logger.d("DarkModeService", `Scheduled: darkmode=${next.darkMode} at ${new Date(next.time).toLocaleString()}`);
    }
    if (!current && !next)
      resumeRetryTimer.stop();

    const mode = current ? current.darkMode : null;
    const changed = mode !== _scheduledMode;
    _scheduledMode = mode;
    if (changed && mode !== null) {
      Logger.i("DarkModeService", `Applying mode: darkmode=${mode}`);
      Settings.data.colorSchemes.darkMode = mode;
    }
  }
}
