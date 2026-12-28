pragma Singleton

import DBus 1.0
import DBus 1.0 as DBusQML
import QtQuick
import Quickshell
import Quickshell.Bluetooth
import Quickshell.Io
import "../../Helpers/BluetoothPairing.js" as BluetoothPairing
import "../../Helpers/BluetoothUtils.js" as BluetoothUtils
import "../../Helpers" as Helpers
import qs.Commons
import qs.Services.UI

Singleton {
  id: root

  readonly property BluetoothAdapter adapter: Bluetooth.defaultAdapter
  readonly property string adapterPath: adapter?.dbusPath ?? ""

  // Power/availability state
  readonly property bool bluetoothAvailable: !!adapter
  readonly property bool enabled: !!adapter && (_observedPowered ?? adapter.enabled)
  readonly property bool blocked: adapter?.state === BluetoothAdapter.Blocked
  readonly property bool powerChanging: adapter?.state === BluetoothAdapter.Enabling || adapter?.state === BluetoothAdapter.Disabling

  // Exposed scanning flag for UI button state; reflects adapter discovery when available
  readonly property bool scanningActive: adapter?.discovering ?? false

  // Adapter discoverability (advertising) flag
  readonly property bool discoverable: adapter?.discoverable ?? false
  readonly property var devices: adapter ? adapter.devices : null
  readonly property var connectedDevices: {
    if (!adapter || !adapter.devices) {
      return [];
    }
    return adapter.devices.values.filter(dev => dev && dev.connected);
  }

  // BlueZ publishes best-effort discovery RSSI; connected-link RSSI is optional.
  readonly property bool rssiEnabled: Settings?.data?.network?.bluetoothRssiPollingEnabled || Settings?.isDebug || false
  property BluetoothRssi rssi: BluetoothRssi {
    enabled: root.enabled && root.rssiEnabled
    connectedDevices: root.connectedDevices
  }

  // Tunables for CLI pairing/connect flow
  property int pairWaitSeconds: 45
  property int connectAttempts: 5
  property int connectRetryIntervalMs: 2000

  // Interaction state
  // The question or code of the current pairing attempt: id, kind, code, entered, service, deviceName.
  property var pairingPrompt: null

  // Internal variables
  property int _pairingSerial: 0
  property int _pairingAttempt: 0 // The attempt the user wants, 0 for none
  property int _pairingProcessAttempt: 0 // The attempt the helper was last started for
  property string _pairingDeviceName: ""
  property var _pairingTarget: null // The device of the wanted attempt, from pairingTarget()
  property var _pairingProcessTarget: null // The device the helper was last started for
  // The current adapter, by an address that stays with it, unlike hciN: {path, address, waiting}.
  // The address is null until BlueZ tells it, and empty if it can't.
  property var _adapterIdentity: null
  property var _pairingCommand: []
  property list<QtObject> _scanViews: []
  property bool _pairingSuspended: false
  property var _observedPowered: null
  property int _powerReadRevision: 0
  property var _powerRequest: null // The power change the user asked for last, until it settles
  property var _powerSent: null // The one BlueZ hasn't answered yet
  readonly property string _adapterInterface: "org.bluez.Adapter1"
  readonly property string _deviceInterface: "org.bluez.Device1"
  readonly property bool _autoConnectAllowed: enabled && !!Settings.data.network.bluetoothAutoConnect && !NetworkService.airplaneModeEnabled
  property var _autoConnectQueue: []
  property var _autoConnectActive: null

  // Persistent cache for per-device auto-connect toggle
  property string cacheFile: Settings.cacheDir + "bluetooth_devices.json"
  property string _cacheState: "" // Empty until the first read ends, then "writable" or "unreadable"
  property var _cacheChanges: [] // Made before the first read ended

  FileView {
    id: cacheFileView
    path: root.cacheFile
    printErrors: false
    // An unfinished write would put its older data back when the next one starts.
    blockWrites: true
    onLoaded: root.cacheRead(BluetoothPairing.holdsRecords(text()))
    onLoadFailed: error => root.cacheRead(error === FileViewError.FileNotFound)

    JsonAdapter {
      id: cacheAdapter
      property var autoConnectSettings: ({})
      // Devices the user has not allowed. Auto-connect leaves them alone until the user starts again.
      // BluetoothPairing.withConsent() describes the keys.
      property var consentWithheld: ({})
    }
  }

  // The only way to change the cache. The first read replaces the adapter's data, so
  // earlier changes wait for it. change() returns whether it changed anything.
  function changeCache(change) {
    if (root._cacheState === "")
      root._cacheChanges.push(change);
    else if (change() && root._cacheState === "writable")
      cacheFileView.writeAdapter();
  }

  // A file that exists but can't be read may hold refusals, so it is never replaced.
  function cacheRead(writable) {
    if (root._cacheState !== "")
      return;
    root._cacheState = writable ? "writable" : "unreadable";
    if (!writable)
      Logger.w("Bluetooth", "Saved device choices are unreadable. Auto-connect stays off and changes are not saved.");
    const changes = root._cacheChanges;
    root._cacheChanges = [];
    for (const change of changes)
      root.changeCache(change);
  }

  // A resume may leave Quickshell's adapter cache stale without a new BlueZ signal.
  Connections {
    target: Time
    function onResumed() {
      root.refreshAdapterPower();
    }
  }

  DBusServiceWatcher {
    connection: SystemBus
    service: "org.bluez"
    onOwnerChanged: (oldOwner, newOwner) => {
      root.bluezOwnerChanged(newOwner !== "");
      root.identifyAdapter();
    }
  }

  DBusSignalWatcher {
    connection: SystemBus
    service: "org.bluez"
    path: root.adapterPath
    iface: "org.freedesktop.DBus.Properties"
    member: "PropertiesChanged"
    onReceived: (member, args) => root.receiveAdapterProperties(args)
  }

  DBusSignalWatcher {
    connection: SystemBus
    service: "org.bluez"
    path: "/"
    iface: "org.freedesktop.DBus.ObjectManager"
    onReceived: (member, args) => root.receiveObjectChange(member, args)
  }

  DBusSignalWatcher {
    connection: SystemBus
    service: "org.bluez"
    path: root._autoConnectActive?.path ?? ""
    iface: "org.freedesktop.DBus.Properties"
    member: "PropertiesChanged"
    onReceived: (member, args) => root.receiveConnectProperties(args)
  }

  on_AutoConnectAllowedChanged: syncAutoConnect()
  onAdapterPathChanged: resetAdapterPower()

  Component.onCompleted: {
    Logger.i("Bluetooth", "Service started");
    Qt.callLater(root.refreshAdapterPower);
    identifyAdapter();
    syncAutoConnect();
  }

  Timer {
    id: autoConnectTimer
    interval: 1500
    repeat: false
    onTriggered: attemptAutoConnect()
  }

  function resetAdapterPower() {
    root.dropPowerRequests();
    root._powerReadRevision++;
    root._observedPowered = null;
    Qt.callLater(root.refreshAdapterPower);
  }

  function bluezOwnerChanged(available) {
    root.dropPowerRequests();
    root._powerReadRevision++;
    root._observedPowered = available ? null : false;
    root.rssi.ownerChanged(available);
    root._autoConnectQueue = [];
    root.settleAutoConnect(root._autoConnectActive);
    if (available)
      Qt.callLater(root.refreshAdapterPower);
  }

  function receiveAdapterProperties(args) {
    if (args[0] !== root._adapterInterface)
      return;
    if (typeof args[1]?.Powered === "boolean") {
      root._powerReadRevision++;
      root._observedPowered = args[1].Powered;
    } else if (args[2]?.includes("Powered")) {
      root.refreshAdapterPower();
    }
  }

  function refreshAdapterPower() {
    if (!root.adapterPath)
      return;
    const current = ++root._powerReadRevision;
    const reply = SystemBus.asyncCall({
                                        service: "org.bluez",
                                        path: root.adapterPath,
                                        iface: "org.freedesktop.DBus.Properties",
                                        member: "Get",
                                        signature: "ss",
                                        arguments: [root._adapterInterface, "Powered"]
                                      });
    reply.finished.connect(function () {
      if (current === root._powerReadRevision && !reply.isError && typeof reply.value === "boolean")
        root._observedPowered = reply.value;
    });
  }

  // Quickshell does not expose the address. Until it is known, auto-connect waits.
  // Each reply belongs to its own identity, also after another adapter became the default.
  function identifyAdapter() {
    root._adapterIdentity = null;
    const path = root.adapter?.dbusPath ?? "";
    if (!path)
      return;
    const identity = {
      path: path,
      address: null,
      waiting: []
    };
    root._adapterIdentity = identity;
    const reply = SystemBus.asyncCall({
                                        service: "org.bluez",
                                        path: identity.path,
                                        iface: "org.freedesktop.DBus.Properties",
                                        member: "Get",
                                        signature: "ss",
                                        arguments: [root._adapterInterface, "Address"]
                                      });
    reply.finished.connect(function () {
      identity.address = !reply.isError && typeof reply.value === "string" ? reply.value.toUpperCase() : "";
      for (const next of identity.waiting.splice(0))
        next();
      if (identity === root._adapterIdentity)
        root.syncAutoConnect();
    });
  }

  // Runs the callback once BlueZ has answered. Until then isConsentWithheld() blocks the device.
  function whenIdentified(identity, callback) {
    if (identity?.address === null)
      identity.waiting.push(callback);
    else
      callback();
  }

  function receiveObjectChange(member, args) {
    const [path, interfaces] = args;
    if (member === "InterfacesAdded" && interfaces?.[root._deviceInterface] !== undefined) {
      root.rssi.setDevicePresent(path, true);
    } else if (member === "InterfacesRemoved" && interfaces?.includes(root._deviceInterface)) {
      root.rssi.setDevicePresent(path, false);
      root._autoConnectQueue = root._autoConnectQueue.filter(device => device?.dbusPath !== path);
      if (root._autoConnectActive?.path === path)
        root.settleAutoConnect(root._autoConnectActive);
    }
  }

  // Adapter power changes are only sent for explicit user actions. They go to BlueZ
  // directly: Quickshell's setter only logs when the adapter is blocked or refuses.
  function setBluetoothEnabled(state) {
    if (!adapter) {
      Logger.d("Bluetooth", "Enable/Disable skipped: no adapter");
      return;
    }
    // Everyone who asks comes through here: panels, control center and IPC.
    if (state && NetworkService.airplaneModeWanted) {
      Logger.w("Bluetooth", "Not turned on: airplane mode is on");
      return;
    }
    const request = {
      path: root.adapterPath,
      enabled: state,
      ready: false // Only waits for BlueZ
    };
    root.retirePowerRequest();
    root._powerRequest = request;
    Logger.i("Bluetooth", "SetBluetoothEnabled", state);
    if (state && root.blocked)
      root.unblockAdapter(request);
    else
      root.sendPowerRequest(request);
  }

  // Nothing that is still under way for the last request may act after this.
  function retirePowerRequest() {
    unblockWait.stop();
    root._powerRequest = null;
  }

  // Another adapter or BlueZ process owes no answer for the last one.
  function dropPowerRequests() {
    root.retirePowerRequest();
    root._powerSent = null;
  }

  function unblockAdapter(request) {
    Logger.d("Bluetooth", "Adapter blocked, attempting rfkill unblock");
    RfkillService.setBlocked("bluetooth", false, {
                               wanted: () => request === root._powerRequest,
                               complete: result => root.adapterUnblocked(request, result)
                             });
  }

  function adapterUnblocked(request, result) {
    if (request !== root._powerRequest)
      return;
    if (!result.success)
      root.powerRequestFailed(request, result.stderr.trim() || result.error);
    else if (root.blocked)
      unblockWait.start();
    else
      root.sendPowerRequest(request);
  }

  // BlueZ hears about the unblock on its own and refuses power until then. A
  // hardware switch keeps it blocked, so ask anyway in the end and report the answer.
  Timer {
    id: unblockWait
    interval: 2000
    repeat: false
    onTriggered: root.sendPowerRequest(root._powerRequest)
  }

  onBlockedChanged: finishUnblockWait()

  function finishUnblockWait() {
    if (root.blocked || !unblockWait.running)
      return;
    unblockWait.stop();
    root.sendPowerRequest(root._powerRequest);
  }

  // BlueZ refuses a change while it is busy with another, so the newest waits for that answer.
  function sendPowerRequest(request) {
    request.ready = true;
    if (root._powerSent)
      return;
    root._powerSent = request;
    const reply = SystemBus.asyncCall({
                                        service: "org.bluez",
                                        path: request.path,
                                        iface: "org.freedesktop.DBus.Properties",
                                        member: "Set",
                                        signature: "ssv",
                                        arguments: [root._adapterInterface, "Powered", new DBusQML.variant(request.enabled)]
                                      });
    reply.finished.connect(() => root.powerRequestAnswered(request, reply.isError ? reply.error.message : ""));
  }

  function powerRequestAnswered(request, error) {
    if (request !== root._powerSent)
      return;
    root._powerSent = null;
    if (request !== root._powerRequest) {
      if (root._powerRequest?.ready)
        root.sendPowerRequest(root._powerRequest);
    } else if (error) {
      root.powerRequestFailed(request, error);
    } else {
      root._powerRequest = null;
      root.refreshAdapterPower();
    }
  }

  function powerRequestFailed(request, error) {
    root._powerRequest = null;
    // A refusal only matters while the adapter isn't where the user wants it.
    if (root.enabled === request.enabled)
      return;
    Logger.w("Bluetooth", "Enable/Disable failed", error);
    ToastService.showWarning(I18n.tr("common.bluetooth"), I18n.tr("toast.bluetooth.state-change-failed"));
  }

  Helpers.BusLease {
    id: discoveryLease
    bus: SystemBus
    service: "org.bluez"
    kind: "discovery"
    onFailed: error => Logger.w("Bluetooth", error)
  }

  function setScanDemand(view, active) {
    const index = _scanViews.indexOf(view);
    if (active && index < 0) {
      _scanViews.push(view);
    } else if (!active && index >= 0) {
      _scanViews.splice(index, 1);
    }
    reconcileDiscovery();
  }

  function reconcileDiscovery() {
    const path = adapter?.dbusPath ?? "";
    discoveryLease.setWanted(path, path && enabled && !_pairingSuspended && _scanViews.length > 0 ? {
                                                                                                      key: "discovery"
                                                                                                    } : null);
  }

  onAdapterChanged: {
    reconcileDiscovery();
    identifyAdapter();
  }
  onEnabledChanged: reconcileDiscovery()
  on_PairingSuspendedChanged: reconcileDiscovery()

  // Toggle adapter discoverability (advertising visibility) via bluetoothctl
  function setDiscoverable(state) {
    if (!adapter) {
      Logger.d("Bluetooth", "Discoverable change skipped: no adapter");
      return;
    }
    try {
      adapter.discoverable = state;
      Logger.i("Bluetooth", "Discoverable state set to:", state);
    } catch (e) {
      Logger.w("Bluetooth", "Failed to change discoverable state", e);
      ToastService.showWarning(I18n.tr("common.bluetooth"), I18n.tr("toast.bluetooth.discoverable-change-failed"));
    }
  }

  function sortDevices(devices) {
    return devices.sort(function (a, b) {
      var aName = a.name || a.deviceName || "";
      var bName = b.name || b.deviceName || "";

      var aHasRealName = aName.indexOf(" ") !== -1 && aName.length > 3;
      var bHasRealName = bName.indexOf(" ") !== -1 && bName.length > 3;

      if (aHasRealName && !bHasRealName) {
        return -1;
      }
      if (!aHasRealName && bHasRealName) {
        return 1;
      }

      var aSignal = (a.signalStrength !== undefined && a.signalStrength > 0) ? a.signalStrength : 0;
      var bSignal = (b.signalStrength !== undefined && b.signalStrength > 0) ? b.signalStrength : 0;
      return bSignal - aSignal;
    });
  }

  function getDeviceIcon(device) {
    if (!device) {
      return "bt-device-generic";
    }
    return BluetoothUtils.deviceIcon(device.name || device.deviceName, device.icon);
  }

  function canConnect(device) {
    if (!device) {
      return false;
    }
    return !device.connected && (device.paired || device.trusted) && !device.pairing && !device.blocked;
  }

  function canDisconnect(device) {
    if (!device) {
      return false;
    }
    return device.connected && !device.pairing && !device.blocked;
  }

  // Textual signal quality (translated)
  function getSignalStrength(device) {
    var p = getSignalPercent(device);
    if (p === null) {
      return I18n.tr("bluetooth.panel.signal-text-unknown");
    }
    if (p >= 80) {
      return I18n.tr("bluetooth.panel.signal-text-excellent");
    }
    if (p >= 60) {
      return I18n.tr("bluetooth.panel.signal-text-good");
    }
    if (p >= 40) {
      return I18n.tr("bluetooth.panel.signal-text-fair");
    }
    if (p >= 20) {
      return I18n.tr("bluetooth.panel.signal-text-poor");
    }
    return I18n.tr("bluetooth.panel.signal-text-very-poor");
  }

  // Numeric helpers for UI rendering
  function getSignalPercent(device) {
    return BluetoothUtils.signalPercent(device, rssi.getPercent(device));
  }

  function getBatteryPercent(device) {
    return BluetoothUtils.batteryPercent(device);
  }

  function getSignalIcon(device) {
    var p = getSignalPercent(device);
    return BluetoothUtils.signalIcon(p);
  }

  function isDeviceBusy(device) {
    if (!device) {
      return false;
    }
    return device.pairing || device.state === BluetoothDevice.Disconnecting || device.state === BluetoothDevice.Connecting || root._autoConnectActive?.device === device || root.isPairingAttempt(device);
  }

  // Return a stable unique key for a device (prefer MAC address)
  function deviceKey(device) {
    return BluetoothUtils.deviceKey(device);
  }

  // Deduplicate a list of devices using the stable key
  function dedupeDevices(devList) {
    return BluetoothUtils.dedupeDevices(devList);
  }

  // Separate capability helpers
  function canPair(device) {
    if (!device) {
      return false;
    }
    return !device.connected && !device.paired && !device.trusted && !device.pairing && !device.blocked;
  }

  // Pairing and unpairing helpers
  function pairDevice(device) {
    if (!device) {
      return;
    }
    ToastService.showNotice(I18n.tr("common.bluetooth"), I18n.tr("common.pairing"), "bluetooth");
    try {
      pairWithBluetoothctl(device);
    } catch (e) {
      Logger.w("Bluetooth", "pairDevice failed", e);
      ToastService.showWarning(I18n.tr("common.bluetooth"), I18n.tr("toast.bluetooth.pair-failed"));
    }
  }

  // Answer the prompt with this ID. An ID that is no longer shown answers nothing.
  // Only the helper knows whether the answer was applied, see pairingExited().
  function answerPairing(id, accept, value) {
    const line = BluetoothPairing.answerLine(root.pairingPrompt, id, accept, value);
    if (!line)
      return;
    pairingProcess.write(line);
    root.pairingPrompt = null;
  }

  // One device object: the same address on another adapter is another device.
  function pairingTarget(device) {
    const path = device?.dbusPath ?? "";
    return {
      path: path,
      adapter: BluetoothPairing.isOnAdapter(path, root._adapterIdentity?.path ?? "") ? root._adapterIdentity : null,
      device: deviceKey(device)
    };
  }

  // Whether an attempt for this device waits for its helper or has one that still runs.
  function isPairingAttempt(device) {
    const target = pairingTarget(device);
    const waiting = root._pairingAttempt !== 0 && root._pairingAttempt !== root._pairingProcessAttempt;
    return (waiting && BluetoothPairing.isSameDevice(root._pairingTarget, target)) || (pairingProcess.running && BluetoothPairing.isSameDevice(root._pairingProcessTarget, target));
  }

  // BlueZ can finish pairing before the user refuses, so the refusal has to outlive the attempt.
  function setConsentWithheld(target, withheld) {
    whenIdentified(target.adapter, () => changeCache(function () {
      const records = cacheAdapter.consentWithheld ?? {};
      const next = BluetoothPairing.withConsent(records, target.adapter?.address ?? "", target.device, withheld);
      if (next === records)
        return false;
      cacheAdapter.consentWithheld = next;
      return true;
    }));
  }

  function isConsentWithheld(device) {
    const target = pairingTarget(device);
    return root._cacheState !== "writable" || BluetoothPairing.isWithheld(cacheAdapter.consentWithheld ?? {}, target.adapter?.address ?? "", target.device);
  }

  function cancelPairing() {
    if (root._pairingTarget)
      setConsentWithheld(root._pairingTarget, true);
    root._pairingAttempt = 0;
    root.pairingPrompt = null;
    pairingProcess.running = false;
    reconcilePairing();
  }

  // One helper runs at a time, so each line has exactly one attempt. A replaced
  // helper finishes before the wanted attempt starts.
  function reconcilePairing() {
    if (pairingProcess.running)
      return;
    if (root._pairingAttempt !== 0 && root._pairingAttempt !== root._pairingProcessAttempt)
      startPairingProcess();
    else
      _pairingSuspended = false;
  }

  // The device can bond, and BlueZ can ask, at any time from here on. It stays
  // blocked until pairingExited(), and beyond that if the shell ends first.
  function startPairingProcess() {
    root._pairingProcessAttempt = root._pairingAttempt;
    root._pairingProcessTarget = root._pairingTarget;
    setConsentWithheld(root._pairingProcessTarget, true);
    pairingProcess.command = root._pairingCommand;
    pairingProcess.running = true;
  }

  function receivePairingLine(line) {
    // Prompt lines can hold a code. Only their kind may reach a log.
    if (!BluetoothPairing.isPromptLine(line)) {
      Logger.d("Bluetooth", line);
      return;
    }
    const previous = root.pairingPrompt;
    root.pairingPrompt = BluetoothPairing.nextPrompt(previous, line, root._pairingProcessAttempt, root._pairingAttempt, root._pairingDeviceName);
    if (!root.pairingPrompt || root.pairingPrompt.id === previous?.id)
      return;
    Logger.i("Bluetooth", "Pairing prompt:", root.pairingPrompt.kind);
  }

  // Pair using bluetoothctl which registers its own BlueZ agent internally.
  function pairWithBluetoothctl(device) {
    if (!device) {
      return;
    }
    var addr = BluetoothUtils.macFromDevice(device);
    if (!addr || addr.length < 7) {
      Logger.w("Bluetooth", "pairWithBluetoothctl: no valid address for device");
      return;
    }

    Logger.i("Bluetooth", "pairWithBluetoothctl", addr);

    root.pairingPrompt = null;
    root._pairingAttempt = ++root._pairingSerial;
    root._pairingDeviceName = device.name || device.deviceName || addr;
    root._pairingTarget = pairingTarget(device);

    const pairWait = Math.max(5, Number(root.pairWaitSeconds) | 0);
    const attempts = Math.max(1, Number(root.connectAttempts) | 0);
    const intervalMs = Math.max(500, Number(root.connectRetryIntervalMs) | 0);
    const intervalSec = Math.max(1, Math.round(intervalMs / 1000));

    // Temporarily pause discovery during pair/connect to reduce HCI churn
    root._pairingSuspended = true;

    const scriptPath = Quickshell.shellDir + "/Scripts/python/src/network/bluetooth-pair.py";
    root._pairingCommand = ["python3", scriptPath, String(addr), String(pairWait), String(attempts), String(intervalSec), device.dbusPath || ""];
    pairingProcess.running = false;
    reconcilePairing();
  }

  // Helper to run bluetoothctl and scripts with consistent error logging
  function btExec(args) {
    try {
      Quickshell.execDetached(args);
    } catch (e) {
      Logger.w("Bluetooth", "btExec failed", e);
    }
  }

  // Status key for a device (untranslated)
  function getStatusKey(device) {
    if (!device) {
      return "";
    }
    try {
      if (device.pairing)
        return "pairing";
      if (device.blocked)
        return "blocked";
      if (device.state === BluetoothDevice.Connecting || root._autoConnectActive?.device === device)
        return "connecting";
      if (device.state === BluetoothDevice.Disconnecting)
        return "disconnecting";
    } catch (_) {}
    return "";
  }

  function unpairDevice(device) {
    forgetDevice(device);
  }

  function getDeviceAutoConnect(device) {
    if (!device || !device.address || !cacheAdapter.autoConnectSettings) {
      return false;
    }
    const mac = device.address;
    const settings = cacheAdapter.autoConnectSettings[mac];
    return settings ? !!settings.autoConnect : false;
  }

  function setDeviceAutoConnect(device, enabled) {
    if (!device || !device.address) {
      return;
    }
    const mac = device.address;
    const deviceName = device.name || device.deviceName || "";
    changeCache(function () {
      const settings = Object.assign({}, cacheAdapter.autoConnectSettings);
      if (enabled) {
        settings[mac] = {
          autoConnect: true,
          deviceName: deviceName
        };
      } else {
        delete settings[mac];
      }
      cacheAdapter.autoConnectSettings = settings;
      return true;
    });
  }

  function syncAutoConnect() {
    if (root._autoConnectAllowed) {
      autoConnectTimer.restart();
    } else {
      autoConnectTimer.stop();
      root._autoConnectQueue = [];
    }
  }

  function canAutoConnect(device) {
    return !!device?.dbusPath && device.paired && !device.connected && !device.blocked && !device.pairing && root.getDeviceAutoConnect(device) && !root.isPairingAttempt(device) && !root.isConsentWithheld(device);
  }

  function attemptAutoConnect() {
    autoConnectTimer.stop();
    if (!root._autoConnectAllowed)
      return;
    root._autoConnectQueue = (root.devices?.values ?? []).filter(device => device !== root._autoConnectActive?.device && root.canAutoConnect(device));
    root.advanceAutoConnect();
  }

  function advanceAutoConnect() {
    if (!root._autoConnectAllowed || root._autoConnectActive)
      return;
    while (root._autoConnectQueue.length > 0) {
      const device = root._autoConnectQueue.shift();
      if (!root.canAutoConnect(device) || !root.devices?.values?.includes(device))
        continue;
      const attempt = {
        device: device,
        path: device.dbusPath
      };
      root._autoConnectActive = attempt;
      Logger.i("Bluetooth", "Auto-connecting to:", device.name || device.deviceName);
      root.connectDeviceWithTrust(device, attempt);
      return;
    }
  }

  function receiveConnectProperties(args) {
    if (args[0] === root._deviceInterface && args[1]?.Connected === true)
      root.settleAutoConnect(root._autoConnectActive);
  }

  function settleAutoConnect(attempt) {
    if (!attempt || attempt !== root._autoConnectActive)
      return;
    root._autoConnectActive = null;
    Qt.callLater(root.advanceAutoConnect);
  }

  function connectDeviceWithTrust(device, attempt) {
    if (!device) {
      return;
    }
    if (isPairingAttempt(device)) {
      Logger.d("Bluetooth", "Connect skipped: the device is still being paired");
      settleAutoConnect(attempt);
      return;
    }
    if (!attempt)
      setConsentWithheld(pairingTarget(device), false);
    try {
      device.trusted = true;
      if (attempt) {
        const reply = SystemBus.asyncCall({
                                            service: "org.bluez",
                                            path: attempt.path,
                                            iface: root._deviceInterface,
                                            member: "Connect"
                                          });
        reply.finished.connect(function () {
          if (attempt === root._autoConnectActive && reply.isError)
            Logger.w("Bluetooth", "Auto-connect failed", reply.error.message);
          root.settleAutoConnect(attempt);
        });
      } else {
        device.connect();
      }
    } catch (e) {
      Logger.w("Bluetooth", "connectDeviceWithTrust failed", e);
      ToastService.showWarning(I18n.tr("common.bluetooth"), I18n.tr("toast.bluetooth.connect-failed"));
      root.settleAutoConnect(attempt);
    }
  }

  function disconnectDevice(device) {
    if (!device) {
      return;
    }
    try {
      device.disconnect();
    } catch (e) {
      Logger.w("Bluetooth", "disconnectDevice failed", e);
      ToastService.showWarning(I18n.tr("common.bluetooth"), I18n.tr("toast.bluetooth.disconnect-failed"));
    }
  }

  function forgetDevice(device) {
    if (!device) {
      return;
    }
    try {
      device.trusted = false;
      device.forget();
    } catch (e) {
      Logger.w("Bluetooth", "forgetDevice failed", e);
      ToastService.showWarning(I18n.tr("common.bluetooth"), I18n.tr("toast.bluetooth.forget-failed"));
    }
  }

  // Interactive pairing process
  Process {
    id: pairingProcess
    stdinEnabled: true // Answers go to the helper here
    stdout: SplitParser {
      onRead: data => root.receivePairingLine(data)
    }
    onRunningChanged: Qt.callLater(root.reconcilePairing)
    onExited: exitCode => root.pairingExited(exitCode)
    environment: ({
                    "LC_ALL": "C"
                  })
  }

  // An attempt succeeds only when the helper says so with exit code 0, and it says so only after
  // every prompt was answered and the answer was applied. Any other device stays blocked, also
  // that of a cancelled or replaced attempt.
  function pairingExited(exitCode) {
    if (BluetoothPairing.isCurrentAttempt(root._pairingProcessAttempt, root._pairingAttempt)) {
      if (exitCode === 0)
        setConsentWithheld(root._pairingProcessTarget, false);
      root._pairingAttempt = 0;
      root.pairingPrompt = null;
    }
    Logger.i("Bluetooth", "Pairing process exited.");
    // Check after a queued replacement has had the chance to begin.
    Qt.callLater(reconcilePairing);
  }
}
