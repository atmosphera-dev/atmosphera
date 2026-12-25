pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/BacklightOwners.js" as Backlights
import "../../Helpers/BrightnessBackend.js" as Backend
import "../../Helpers/BrightnessIntent.js" as Intent
import "../../Helpers" as Helpers
import qs.Commons

Singleton {
  id: root

  property list<var> ddcMonitors: []
  readonly property list<Monitor> monitors: variants.instances
  property bool appleDisplayPresent: false
  // What the last scan found; null until the first one is done.
  property var backlights: null
  readonly property list<var> availableBacklightDevices: (backlights ?? []).map(backlight => backlight.device)
  // The backlight of each output that has one, by output name.
  readonly property var backlightOwners: Backlights.assign(Quickshell.screens.map(screen => screen.name), backlights ?? [], usesBacklight, chosenBacklightName)
  readonly property Helpers.BoundedProcess backlightScanner: Helpers.BoundedProcess {}
  property bool _scanWanted: false

  function getMonitorForScreen(screen: ShellScreen): var {
    return monitors.find(m => m.modelData === screen);
  }

  signal backlightsScanned

  // Signal emitted when a specific monitor's brightness changes, includes monitor context
  signal monitorBrightnessChanged(var monitor, real newBrightness)

  function getAvailableMethods(): list<string> {
    var methods = [];
    if (Settings.data.brightness.enableDdcSupport && monitors.some(m => m.isDdc))
      methods.push("ddcutil");
    if (monitors.some(m => !m.isDdc))
      methods.push("internal");
    if (appleDisplayPresent)
      methods.push("apple");
    return methods;
  }

  // Global helpers for IPC and shortcuts
  function increaseBrightness(): void {
    monitors.forEach(m => m.increaseBrightness());
  }

  function decreaseBrightness(): void {
    monitors.forEach(m => m.decreaseBrightness());
  }

  function setBrightness(value: real): void {
    monitors.forEach(m => m.setBrightnessDebounced(value));
  }

  function getDetectedDisplays(): list<var> {
    return detectedDisplays;
  }

  function normalizeBacklightDevicePath(devicePath): string {
    if (devicePath === undefined || devicePath === null)
      return "";

    var normalized = String(devicePath).trim();
    if (normalized === "")
      return "";

    if (normalized.startsWith("/sys/class/backlight/"))
      return normalized;

    if (normalized.indexOf("/") === -1)
      return "/sys/class/backlight/" + normalized;

    return normalized;
  }

  function getBacklightDeviceName(devicePath): string {
    var normalized = normalizeBacklightDevicePath(devicePath);
    if (normalized === "")
      return "";

    var parts = normalized.split("/");
    while (parts.length > 0 && parts[parts.length - 1] === "") {
      parts.pop();
    }
    return parts.length > 0 ? parts[parts.length - 1] : "";
  }

  function getMappedBacklightDevice(outputName): string {
    var normalizedOutput = String(outputName || "").trim();
    if (normalizedOutput === "")
      return "";

    var mappings = Settings.data.brightness.backlightDeviceMappings || [];
    for (var i = 0; i < mappings.length; i++) {
      var mapping = mappings[i];
      if (!mapping || typeof mapping !== "object")
        continue;

      if (String(mapping.output || "").trim() === normalizedOutput)
        return normalizeBacklightDevicePath(mapping.device || "");
    }

    return "";
  }

  function chosenBacklightName(outputName): string {
    return getBacklightDeviceName(getMappedBacklightDevice(outputName));
  }

  function ddcMonitorFor(outputName): var {
    return Settings.data.brightness.enableDdcSupport ? ddcMonitors.find(monitor => monitor.connector === outputName) ?? null : null;
  }

  // How an output is controlled: "apple", "ddcutil" or "internal", by a backlight.
  function methodFor(outputName): string {
    const screen = Quickshell.screens.find(candidate => candidate.name === outputName);
    if (appleDisplayPresent && screen?.model.startsWith("StudioDisplay"))
      return "apple";
    return ddcMonitorFor(outputName) ? "ddcutil" : "internal";
  }

  function usesBacklight(outputName): bool {
    return methodFor(outputName) === "internal";
  }

  // The backlight this output has while the user picks none for it, or "".
  function automaticBacklightDevice(outputName): string {
    const outputs = Quickshell.screens.map(screen => screen.name);
    const owners = Backlights.assign(outputs, backlights ?? [], usesBacklight, output => output === outputName ? "" : chosenBacklightName(output));
    return owners[outputName]?.device ?? "";
  }

  function setMappedBacklightDevice(outputName, devicePath): void {
    var normalizedOutput = String(outputName || "").trim();
    if (normalizedOutput === "")
      return;

    var normalizedDevicePath = normalizeBacklightDevicePath(devicePath);
    var mappings = Settings.data.brightness.backlightDeviceMappings || [];
    var nextMappings = [];
    var replaced = false;

    for (var i = 0; i < mappings.length; i++) {
      var mapping = mappings[i];
      if (!mapping || typeof mapping !== "object")
        continue;

      var mappingOutput = String(mapping.output || "").trim();
      var mappingDevice = normalizeBacklightDevicePath(mapping.device || "");
      if (mappingOutput === "" || mappingDevice === "")
        continue;

      if (mappingOutput === normalizedOutput) {
        if (!replaced && normalizedDevicePath !== "") {
          nextMappings.push({
                              "output": normalizedOutput,
                              "device": normalizedDevicePath
                            });
        }
        replaced = true;
      } else {
        nextMappings.push({
                            "output": mappingOutput,
                            "device": mappingDevice
                          });
      }
    }

    if (!replaced && normalizedDevicePath !== "") {
      nextMappings.push({
                          "output": normalizedOutput,
                          "device": normalizedDevicePath
                        });
    }

    Settings.data.brightness.backlightDeviceMappings = nextMappings;
  }

  function scanBacklightDevices(): void {
    // What changed during a scan is covered by one more afterwards.
    _scanWanted = backlightScanner.running;
    if (!_scanWanted)
      backlightScanner.run(Backlights.scanCommand(), result => finishBacklightScan(result));
  }

  function finishBacklightScan(result): void {
    // A failed scan says nothing about the backlights already known.
    backlights = result.success ? Backlights.parseScan(result.stdout) : (backlights ?? []);
    backlightsScanned();
    if (_scanWanted)
      scanBacklightDevices();
  }

  reloadableId: "brightness"

  Component.onCompleted: {
    Logger.i("Brightness", "Service started");
    scanBacklightDevices();
    if (Settings.data.brightness.enableDdcSupport) {
      ddcProc.running = true;
    }
  }

  onMonitorsChanged: {
    ddcMonitors = [];
    scanBacklightDevices();
    if (Settings.data.brightness.enableDdcSupport) {
      ddcProc.running = true;
    }
  }

  Connections {
    target: Settings.data.brightness
    function onEnableDdcSupportChanged() {
      if (Settings.data.brightness.enableDdcSupport) {
        // Re-detect DDC monitors when enabled
        ddcMonitors = [];
        ddcProc.running = true;
      } else {
        // Clear DDC monitors when disabled
        ddcMonitors = [];
      }
    }
    function onBacklightDeviceMappingsChanged() {
      scanBacklightDevices();
    }
  }

  Variants {
    id: variants
    model: Quickshell.screens
    Monitor {}
  }

  // Check for Apple Display support
  Process {
    running: true
    command: ["sh", "-c", "which asdbctl >/dev/null 2>&1 && asdbctl get || echo ''"]
    stdout: StdioCollector {
      onStreamFinished: root.appleDisplayPresent = text.trim().length > 0
    }
  }

  // Detect DDC monitors
  Process {
    id: ddcProc
    property list<var> ddcMonitors: []
    command: ["ddcutil", "detect", "--enable-dynamic-sleep", "--sleep-multiplier=0.5"]
    stdout: StdioCollector {
      onStreamFinished: {
        var displays = text.trim().split("\n\n");
        ddcProc.ddcMonitors = displays.map(d => {
          var ddcModelMatch = d.match(/(This monitor does not support DDC\/CI|Invalid display)/);
          var modelMatch = d.match(/Model:\s*(.*)/);
          var busMatch = d.match(/I2C bus:[ ]*\/dev\/i2c-([0-9]+)/);
          var connectorMatch = d.match(/DRM[_ ]connector:\s*card\d+-(.+)/);
          var ddcModel = ddcModelMatch ? ddcModelMatch.length > 0 : false;
          var model = modelMatch ? modelMatch[1] : "Unknown";
          var bus = busMatch ? busMatch[1] : "Unknown";
          var connector = connectorMatch ? connectorMatch[1].trim() : "";
          Logger.i("Brightness", "Detected DDC Monitor:", model, "connector:", connector, "bus:", bus, "is DDC:", !ddcModel);
          return {
            "model": model,
            "busNum": bus,
            "connector": connector,
            "isDdc": !ddcModel
          };
        });
        root.ddcMonitors = ddcProc.ddcMonitors.filter(m => m.isDdc);
      }
    }
  }

  component Monitor: QtObject {
    id: monitor

    required property ShellScreen modelData
    readonly property bool isDdc: root.ddcMonitorFor(modelData.name) !== null
    readonly property string busNum: root.ddcMonitors.find(m => m.connector === modelData.name)?.busNum ?? ""
    readonly property bool isAppleDisplay: method === "apple"
    readonly property string method: root.methodFor(modelData.name)
    // The backlight that belongs to this output; null when it has none.
    readonly property var backlight: root.backlightOwners[modelData.name] ?? null
    readonly property string backendKey: Backend.key(method, busNum, backlight?.identity ?? "")

    // Check if brightness control is available for this monitor
    readonly property bool brightnessControlAvailable: {
      if (isAppleDisplay)
        return true;
      if (isDdc)
        return true;
      // For internal displays, check if its own backlight could be read
      return brightnessPath !== "";
    }

    property real brightness
    property real lastBrightness: 0
    readonly property var intent: Intent.create()
    // Why the last command failed; empty after one that worked.
    property string commandError: ""

    // For internal displays - store the backlight device path
    property string backlightDevice: ""
    property string brightnessPath: ""
    property string maxBrightnessPath: ""
    property int maxBrightness: 100
    readonly property bool initInProgress: !_probed
    // Counts the ways this display has been controlled. Readings and requests
    // from before a change belong to the old way and are dropped.
    property int backendEpoch: 0
    property bool _ready: false
    property bool _probed: false
    property bool _readWanted: false
    // A scan has to say which backlight this is before anything is asked of it.
    property bool _awaitsScan: false
    // The newest request made before a backlight could no longer be read. The
    // scan says whether it is still for the right one.
    property int _doubtedRequest: 0

    readonly property Helpers.BoundedProcess reader: Helpers.BoundedProcess {}
    readonly property Helpers.BoundedProcess writer: Helpers.BoundedProcess {}

    // Signal for brightness changes
    signal brightnessUpdated(real newBrightness)

    function currentBackend(): var {
      return {
        epoch: backendEpoch,
        method: method,
        bus: busNum,
        device: method === "internal" ? (backlight?.device ?? "") : ""
      };
    }

    function useDevice(device: string): void {
      backlightDevice = device;
      brightnessPath = device !== "" ? device + "/brightness" : "";
      maxBrightnessPath = device !== "" ? device + "/max_brightness" : "";
    }

    // Start over with the current way of controlling this display. A write that
    // is already running finishes first; it cannot be redirected or undone.
    function changeBackend(): void {
      // Requests made during a scan are for the backlight it finds, older ones are not.
      if (_awaitsScan && method === "internal") {
        backendEpoch++;
        commandError = "";
        Intent.discardThrough(intent, _doubtedRequest);
      } else {
        endRequests();
      }
      _awaitsScan = method === "internal" && !root.backlights;
      // Only a reading from before the change is stopped; the new one follows it.
      const reading = reader.running;
      findDevice();
      if (reading)
        reader.stop("The display is controlled another way now");
    }

    // Requests accepted for one device are never sent to the next.
    function endRequests(): void {
      backendEpoch++;
      timer.stop();
      Intent.discard(intent);
      commandError = "";
    }

    // The backlight is gone, was busy, or there was none. See what is there now.
    // If it is the same one, what was asked of it goes on.
    function lookForBacklight(): void {
      _doubtedRequest = intent.serial;
      _probed = false;
      useDevice("");
      _awaitsScan = true;
      root.scanBacklightDevices();
    }

    // A scan that gave this output another backlight has already started over.
    function finishScan(): void {
      if (!_awaitsScan)
        return;
      _awaitsScan = false;
      findDevice();
    }

    readonly property Connections scans: Connections {
      target: root
      function onBacklightsScanned() {
        monitor.finishScan();
      }
    }

    function findDevice(): void {
      _probed = false;
      maxBrightness = 100;
      useDevice("");
      refreshBrightnessFromSystem();
    }

    // Function to actively refresh the brightness from system
    function refreshBrightnessFromSystem(): void {
      if (_awaitsScan)
        return;
      const probing = !_probed;
      const settled = Intent.idle(intent);
      // Requests made meanwhile are covered by one more reading afterwards.
      _readWanted = reader.running || (!probing && !settled);
      if (_readWanted)
        return;
      const backend = currentBackend();
      const serial = intent.serial;
      const command = Backend.readCommand(backend);
      if (command)
        reader.run(command, result => finishReading(backend, probing, settled ? serial : -1, result));
      else
        finishReading(backend, probing, -1, null);
    }

    function finishReading(backend, probing, serial, result): void {
      if (backend.epoch === backendEpoch) {
        const reading = result?.success ? Backend.parseReading(backend, result.stdout) : null;
        if (!reading && !probing && backend.method === "internal") {
          lookForBacklight();
          return;
        }
        _probed = true;
        useDevice(reading ? backend.device : "");
        if (reading) {
          maxBrightness = reading.maximum;
          if (serial === intent.serial && Intent.idle(intent))
            showReading(reading.value, probing);
          else
            _readWanted = true;
        }
      }
      sendLatest();
      if (_readWanted)
        refreshBrightnessFromSystem();
    }

    function showReading(value: real, first: bool): void {
      if (first) {
        brightness = value;
        Logger.d("Brightness", "First brightness reading:", modelData.name, method, value);
      } else if (Math.abs(value - brightness) > 0.001 || brightness === 0) {
        brightness = value;
        brightnessUpdated(brightness);
        root.monitorBrightnessChanged(monitor, brightness);
        Logger.d("Brightness", "Refreshed brightness from system:", modelData.name, brightness);
      }
    }

    // FileView to watch for external brightness changes (internal displays only)
    readonly property FileView brightnessWatcher: FileView {
      id: brightnessWatcher
      // Only set path for internal displays with a valid brightness path
      path: (!monitor.isDdc && !monitor.isAppleDisplay && monitor.brightnessPath !== "") ? monitor.brightnessPath : ""
      watchChanges: path !== ""
      onFileChanged: {
        // When a file change is detected, actively refresh from system
        // to ensure we get the most up-to-date value
        Qt.callLater(() => {
          monitor.refreshBrightnessFromSystem();
        });
      }
    }

    readonly property real stepSize: Settings.data.brightness.brightnessStep / 100.0

    // Timer for debouncing rapid changes
    readonly property Timer timer: Timer {
      interval: monitor.isDdc ? 250 : 33
      onTriggered: monitor.sendDebounced()
    }

    function clampBrightness(value: real): real {
      return Intent.clamp(value, Settings.data.brightness.enforceMinimum && isDdc ? 0.01 : 0);
    }

    // A display without a control takes no requests, also not from "all displays".
    function acceptsRequests(): bool {
      return !_probed || brightnessControlAvailable;
    }

    function setBrightnessDebounced(value: real): void {
      if (!acceptsRequests())
        return;
      Intent.request(intent, clampBrightness(value), false);
      timer.start();
    }

    function increaseBrightness(): void {
      setBrightnessDebounced(Intent.latest(intent, brightness) + stepSize);
    }

    function decreaseBrightness(): void {
      setBrightnessDebounced(Intent.latest(intent, brightness) - stepSize);
    }

    function setBrightness(value: real): void {
      if (!acceptsRequests())
        return;
      timer.stop();
      Intent.request(intent, clampBrightness(value), true);
      publishRequested();
      sendLatest();
    }

    function sendDebounced(): void {
      if (!intent.pending)
        return;
      Intent.markReady(intent);
      publishRequested();
      sendLatest();
    }

    // Show the requested value at once; the command follows.
    function publishRequested(): void {
      monitor.brightness = intent.pending.value;
      monitor.brightnessUpdated(monitor.brightness);
      root.monitorBrightnessChanged(monitor, monitor.brightness);
    }

    function sendLatest(): void {
      // The first reading finds the device and its range.
      if (!_probed || writer.running)
        return;
      const write = Intent.takeReadyWrite(intent);
      if (!write)
        return;
      const epoch = backendEpoch;
      const command = Backend.writeCommand(currentBackend(), write.value, maxBrightness, Settings.data.brightness.enforceMinimum);
      if (command)
        writer.run(command, result => settleWrite(write, epoch, result.error));
      else
        settleWrite(write, epoch, "No brightness control for this display");
    }

    // Every way a command can end comes here, so none can block the next one.
    function settleWrite(write, epoch: int, error: string): void {
      if (!Intent.settleWrite(intent, write))
        return;
      if (epoch === backendEpoch) {
        commandError = error;
        if (error) {
          Logger.w("Brightness", "Could not set brightness for", monitor.modelData.name + ":", error);
          // The control shows a value the device never took.
          _readWanted = true;
        }
      }
      sendLatest();
      if (_readWanted)
        refreshBrightnessFromSystem();
    }

    onBackendKeyChanged: if (_ready)
                           changeBackend()
    Component.onCompleted: {
      _ready = true;
      changeBackend();
    }
  }
}
