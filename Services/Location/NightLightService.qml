pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/NightLightPosition.js" as Position
import "../../Helpers" as Helpers
import qs.Commons
import qs.Services.UI

Singleton {
  id: root

  // Night Light properties - directly bound to settings
  readonly property var params: Settings.data.nightLight
  property var lastCommand: []

  // Crash tracking for auto-restart
  property int _crashCount: 0
  property int _maxCrashes: 5
  // The command whose failures are being counted
  property string _crashCommand: ""
  // Where the sunset schedule was last calculated for
  property var _position: null

  // Only the process started here is ever stopped. Another wlsunset may belong
  // to the user or to another session. Ours ends with this shell, even after a
  // crash, because a survivor would keep the gamma control from the next one.
  readonly property var _endWithShell: ["setpriv", "--pdeathsig", "TERM"]
  Component.onCompleted: apply()

  Timer {
    id: restartTimer
    interval: 2000
    repeat: false
    onTriggered: root.retryCurrentCommand()
  }

  Timer {
    id: manualScheduleTimer
    repeat: false
    onTriggered: {
      Logger.i("NightLight", "Manual schedule: phase boundary reached");
      root.apply();
    }
  }

  function timeToMinutes(timeStr) {
    var parts = timeStr.split(":").map(Number);
    return parts[0] * 60 + parts[1];
  }

  function isManualMode() {
    return !params.forced && !params.autoSchedule;
  }

  function isCurrentlyNight() {
    var now = new Date();
    var nowMin = now.getHours() * 60 + now.getMinutes();
    var sunsetMin = timeToMinutes(params.manualSunset);
    var sunriseMin = timeToMinutes(params.manualSunrise);

    if (sunsetMin < sunriseMin) {
      // Inverted: e.g. sunset=03:00, sunrise=07:00 → night is [03:00, 07:00)
      return nowMin >= sunsetMin && nowMin < sunriseMin;
    } else {
      // Normal: e.g. sunset=18:00, sunrise=06:00 → night is [18:00, 06:00)
      return nowMin >= sunsetMin || nowMin < sunriseMin;
    }
  }

  function msUntilNextBoundary() {
    var now = new Date();
    var nowMin = now.getHours() * 60 + now.getMinutes();
    var sunsetMin = timeToMinutes(params.manualSunset);
    var sunriseMin = timeToMinutes(params.manualSunrise);

    var targetMin = isCurrentlyNight() ? sunriseMin : sunsetMin;
    var diffMin = targetMin - nowMin;
    if (diffMin <= 0)
      diffMin += 1440;

    return diffMin * 60 * 1000 - now.getSeconds() * 1000 - now.getMilliseconds();
  }

  function applyManualSchedule(force) {
    var night = isCurrentlyNight();

    if (night) {
      var cmd = ["wlsunset"];
      cmd.push("-t", `${params.nightTemp}`, "-T", `${params.dayTemp}`);
      cmd.push("-S", "23:59");
      cmd.push("-s", "00:00");
      cmd.push("-d", 1);

      setRunnerCommand(cmd, force);
      Logger.i("NightLight", "Manual schedule: night phase - wlsunset forced on");
    } else {
      setRunnerCommand(null);
      Logger.i("NightLight", "Manual schedule: day phase - wlsunset stopped");
    }

    var ms = msUntilNextBoundary();
    manualScheduleTimer.interval = Math.max(ms, 1000);
    manualScheduleTimer.restart();
    Logger.i("NightLight", "Manual schedule: next boundary in " + Math.round(ms / 1000) + "s");
  }

  function apply(force = false) {
    if (!params.enabled) {
      disableRunner();
      return;
    }

    if (isManualMode()) {
      applyManualSchedule(force);
      return;
    }

    // Leaving manual mode ends its schedule and process at once, also while the
    // location is still unknown.
    manualScheduleTimer.stop();
    updatePosition();
    setRunnerCommand(params.forced || _position ? buildCommand() : null, force);
  }

  // The location is unknown from the moment the user changes it until it has been
  // looked up, which can take long offline. The last position stays in use.
  function updatePosition() {
    if (LocationService.coordinatesReady)
      _position = Position.follow(_position, LocationService.stableLatitude, LocationService.stableLongitude);
  }

  function followLocation() {
    if (params.autoSchedule && !params.forced)
      apply();
  }

  function setRunnerCommand(command, replace = false) {
    const different = command && JSON.stringify(command) !== _crashCommand;
    if (replace || different)
      restartTimer.stop();
    // Starting is not proof that wlsunset works, so failures add up until a
    // different command is wanted.
    if (different) {
      _crashCommand = JSON.stringify(command);
      _crashCount = 0;
    }
    lastCommand = command || [];
    // A failed command waits for its retry, also when it was withdrawn and
    // wanted again in the meantime.
    if (!command || !restartTimer.running)
      runner.setCommand(command ? _endWithShell.concat(command) : null, replace);
  }

  function disableRunner() {
    manualScheduleTimer.stop();
    resumeRetryTimer.stop();
    restartTimer.stop();
    _crashCount = 0;
    _crashCommand = "";
    setRunnerCommand(null);
  }

  function retryCurrentCommand() {
    if (!params.enabled || lastCommand.length === 0)
      return;
    Logger.w("NightLight", "Restarting after crash...");
    apply();
    runner.retry();
  }

  function buildCommand() {
    var cmd = ["wlsunset"];
    if (params.forced) {
      // Force immediate full night temperature regardless of time
      // Keep distinct day/night temps but set times so we're effectively always in "night"
      cmd.push("-t", `${params.nightTemp}`, "-T", `${params.dayTemp}`);
      // Night spans from sunset (00:00) to sunrise (23:59) covering almost the full day
      cmd.push("-S", "23:59"); // sunrise very late
      cmd.push("-s", "00:00"); // sunset at midnight
      // Near-instant transition
      cmd.push("-d", 1);
    } else if (params.autoSchedule) {
      cmd.push("-t", `${params.nightTemp}`, "-T", `${params.dayTemp}`);
      cmd.push("-l", _position.latitude, "-L", _position.longitude);
      cmd.push("-d", 60 * 15); // 15min progressive fade at sunset/sunrise
    }
    return cmd;
  }

  // Observe setting changes and location readiness
  Connections {
    target: Settings.data.nightLight
    function onEnabledChanged() {
      apply();
      // Toast: night light toggled
      const enabled = !!Settings.data.nightLight.enabled;
      ToastService.showNotice(I18n.tr("common.night-light"), enabled ? I18n.tr("common.enabled") : I18n.tr("common.disabled"), enabled ? "nightlight-on" : "nightlight-off");
    }
    function onForcedChanged() {
      apply();
      if (Settings.data.nightLight.enabled) {
        ToastService.showNotice(I18n.tr("common.night-light"), Settings.data.nightLight.forced ? I18n.tr("toast.night-light.forced") : I18n.tr("toast.night-light.normal"), Settings.data.nightLight.forced ? "nightlight-forced" : "nightlight-on");
      }
    }
    function onNightTempChanged() {
      apply();
    }
    function onDayTempChanged() {
      apply();
    }
    function onManualSunriseChanged() {
      apply();
    }
    function onManualSunsetChanged() {
      apply();
    }
    function onAutoScheduleChanged() {
      apply();
    }
  }

  Connections {
    target: LocationService
    // Latitude, longitude and readiness change one after another. Wait for the
    // whole position instead of starting wlsunset for half of it.
    function onCoordinatesReadyChanged() {
      Qt.callLater(root.followLocation);
    }
    function onStableLatitudeChanged() {
      Qt.callLater(root.followLocation);
    }
    function onStableLongitudeChanged() {
      Qt.callLater(root.followLocation);
    }
  }

  Timer {
    id: resumeRetryTimer
    interval: 2000
    repeat: false
    onTriggered: {
      Logger.i("NightLight", "Resume retry - re-applying night light again");
      root.apply(true);
    }
  }

  Connections {
    target: Time
    function onResumed() {
      Logger.i("NightLight", "System resumed - re-applying night light");
      root.apply(true);
      resumeRetryTimer.restart();
    }
  }

  Helpers.ProcessLease {
    id: runner
    onStarted: command => root.runnerStarted(command)
    onFailed: error => root.runnerFailed(error)
  }

  function runnerStarted(command) {
    Logger.i("NightLight", "Wlsunset started:", command);
  }

  function runnerFailed(error) {
    if (!params.enabled || lastCommand.length === 0)
      return;
    _crashCount++;
    if (_crashCount <= _maxCrashes) {
      Logger.w("NightLight", "wlsunset failed: " + error + ", restarting in 2s... (attempt " + _crashCount + "/" + _maxCrashes + ")");
      restartTimer.start();
    } else {
      Logger.e("NightLight", "Wlsunset crashed too many times (" + _maxCrashes + "), giving up");
    }
  }
}
