pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/SensorReadings.js" as SensorReadings
import "../../Helpers/ThermalHistory.js" as ThermalHistory
import "../../Helpers/ThermalWarnings.js" as ThermalWarnings
import qs.Commons
import qs.Services.Locker
import qs.Services.System
import qs.Services.UI

// HardwareHealthService — visibility + early warning layer over
// SystemStatService's hwmon inventory.
//
// - Thermal early-warning: per-sensor crit-derived thresholds (warn at
//   crit - warnOffsetC, sustained polls, hysteresis re-arm, rate-limited,
//   per-sensor "mute 1h" action). THERMTRIP gives no second chance; the
//   warning is the only userspace lever. The shell warns — it never acts.
// - Shell-owned thermal history: per-file fdatasync'd 30s line log at
//   ~/.cache/atmosphera/thermal-history.log (user-space, no privileges),
//   self-trimming. Powers the long-range curve in the system stats panel.
// - Unclean-shutdown notice: reads /run/atmosphera/last-shutdown-unclean
//   (machine-side marker contract) at session start and toasts once.
Singleton {
  id: root

  // Per-sensor warning state: { id: { strikes, active, pending, mutedUntil, lastWarnedAt } }
  property var _warnState: ({})
  property bool _uncleanNotified: false

  readonly property int hysteresisC: 10
  readonly property int rateLimitMs: 600000 // 10 min per sensor
  readonly property int muteDurationMs: 3600000 // 1 h

  function init() {
    Logger.i("HardwareHealth", "Service started");
  }

  // -------------------------------------------------------
  // Both features read the sensors for themselves, also while the session is
  // locked and nothing on screen shows them.

  SystemStatDemand {
    label: "thermal warnings"
    kind: "sensors"
    needed: Settings.data.hardwareHealth.thermalWarnings
  }

  SystemStatDemand {
    label: "thermal history"
    kind: "history"
    needed: historyTimer.running
  }

  Connections {
    target: SystemStatService
    function onSensorsSampled(readings, fanReadings) {
      root._evaluate(readings);
      root._seen = ThermalHistory.withSensors(root._seen, SensorReadings.hottestReading(readings), SensorReadings.fastestReading(fanReadings));
    }
    function onCpuTempSampled(celsius) {
      root._seen = ThermalHistory.withCpu(root._seen, celsius);
    }
    function onLoadSampled(load1) {
      root._seen = ThermalHistory.withLoad(root._seen, load1);
    }
  }

  // Readings from before a suspend say nothing about the time after it.
  Connections {
    target: Time
    function onResumed() {
      root._seen = ThermalHistory.nothing();
    }
  }

  // -------------------------------------------------------
  // Thermal early-warning

  function _evaluate(readings) {
    if (!Settings.data.hardwareHealth.thermalWarnings) {
      root._warnState = ThermalWarnings.interrupted(root._warnState);
      return;
    }
    const result = ThermalWarnings.evaluate(root._warnState, readings, {
                                              "offset": Settings.data.hardwareHealth.warnOffsetC,
                                              "sustained": Settings.data.hardwareHealth.sustainedPolls,
                                              "hysteresis": root.hysteresisC,
                                              "rateLimit": root.rateLimitMs,
                                              "now": Date.now(),
                                              // A notice behind a lock is gone before anyone can see it.
                                              "unseen": LockObservationService.active
                                            });
    root._warnState = result.state;
    result.withheld.forEach(warning => root._logWarning("Thermal warning, shown after the unlock:", warning.sensor));
    result.warnings.forEach(warning => root._warn(warning.sensor, warning.threshold));
  }

  function _logWarning(text, sensor) {
    Logger.w("HardwareHealth", text, sensor.label || sensor.chip, sensor.temp + "°C", "(crit", sensor.crit + "°C)");
  }

  function _warn(sensor, threshold) {
    var label = sensor.label || sensor.chip;
    root._logWarning("Thermal warning:", sensor);
    ToastService.showWarning(I18n.tr("toast.hardware.thermal-title"), I18n.tr("toast.hardware.thermal-warning", {
                                                                                "sensor": label,
                                                                                "temp": sensor.temp,
                                                                                "crit": sensor.crit
                                                                              }), 8000, I18n.tr("toast.hardware.mute-1h"), function () {
                                                                                root._mute(sensor.id);
                                                                              });
  }

  function _mute(sensorId) {
    var state = Object.assign({}, root._warnState);
    var entry = Object.assign({}, state[sensorId] || {});
    entry.mutedUntil = Date.now() + muteDurationMs;
    state[sensorId] = entry;
    root._warnState = state;
  }

  // -------------------------------------------------------
  // Shell-owned thermal history log (per-file fdatasync, self-trimming)

  // What was read since the last line.
  property var _seen: ThermalHistory.nothing()
  readonly property string _logPath: Settings.cacheDir + "thermal-history.log"
  readonly property string _loggerScript: Quickshell.shellDir + "/Scripts/python/src/hardware/thermal-history-logger.py"

  Process {
    id: logProcess
    command: ["python3", "-B", root._loggerScript, root._logPath]
    // Closed to end a logger, which then writes all it was sent before it exits.
    stdinEnabled: true
    running: false
    onExited: root._loggerEnded()
  }

  // Lines that came while a logger was ending. The next one gets them.
  property string _queuedLines: ""

  Timer {
    id: historyTimer
    interval: 30000
    repeat: true
    running: false
    onTriggered: root._writeHistoryLine()
  }

  Connections {
    target: Settings.data.hardwareHealth
    function onEnableHistoryLogChanged() {
      root._syncLogger();
    }
  }

  Connections {
    target: SystemStatService
    function onSensorsChanged() {
      root._syncLogger();
    }
  }

  function _syncLogger() {
    var want = Settings.data.hardwareHealth.enableHistoryLog && SystemStatService.sensors.length > 0;
    if (want && !logProcess.running) {
      logProcess.running = true;
    } else if (!want && logProcess.running) {
      logProcess.stdinEnabled = false;
    }
    historyTimer.running = want;
  }

  function _loggerEnded() {
    const asked = !logProcess.stdinEnabled;
    logProcess.stdinEnabled = true;
    if (!asked && historyTimer.running)
      Logger.w("HardwareHealth", "Thermal history logger exited, restarting at the next line");
    const lines = root._queuedLines;
    root._queuedLines = "";
    if (lines !== "")
      root._sendLines(lines);
    // It may have been switched on again meanwhile.
    if (asked)
      root._syncLogger();
  }

  function _sendLines(lines) {
    if (!logProcess.stdinEnabled) {
      root._queuedLines += lines;
      return;
    }
    // Also starts a logger that exited. The first line waits in its input.
    if (!logProcess.running)
      logProcess.running = true;
    logProcess.write(lines);
  }

  function _writeHistoryLine() {
    const battery = BatteryService.batteryReady ? {
                                                    percentage: BatteryService.batteryPercentage,
                                                    pluggedIn: BatteryService.batteryPluggedIn
                                                  } : null;
    root._sendLines(ThermalHistory.line(new Date(), root._seen, battery) + "\n");
    root._seen = ThermalHistory.nothing();
  }

  // -------------------------------------------------------
  // Unclean-shutdown notice (marker written by the machine-side
  // systemd pair; absent file = clean or unsupported, stay silent)

  FileView {
    id: uncleanMarker
    path: "/run/atmosphera/last-shutdown-unclean"
    printErrors: false
    onLoaded: {
      if (!root._uncleanNotified && Settings.data.hardwareHealth.uncleanShutdownNotice) {
        root._uncleanNotified = true;
        Logger.w("HardwareHealth", "Previous shutdown was not clean");
        ToastService.showWarning(I18n.tr("toast.hardware.unclean-shutdown-title"), I18n.tr("toast.hardware.unclean-shutdown"), 8000);
      }
    }
    onLoadFailed: {} // no marker — nothing to report
  }

  Component.onCompleted: {
    uncleanMarker.reload();
    root._syncLogger();
  }
}
