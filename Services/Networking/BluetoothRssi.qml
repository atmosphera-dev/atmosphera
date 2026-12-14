pragma ComponentBehavior: Bound

import DBus 1.0
import QtQuick
import Quickshell
import "../../Helpers/BluetoothUtils.js" as BluetoothUtils

Scope {
  id: root

  property bool enabled: false
  property var connectedDevices: []
  readonly property string deviceInterface: "org.bluez.Device1"

  function getPercent(device) {
    if (root.enabled && device?.dbusPath) {
      for (const sample of samples.instances) {
        if (sample.devicePath === device.dbusPath)
          return BluetoothUtils.dbmToPercent(sample.dbm);
      }
    }
    return null;
  }

  function setDevicePresent(path, present) {
    for (const sample of samples.instances) {
      if (sample.devicePath === path)
        sample.setPresent(present);
    }
  }

  function ownerChanged(available) {
    for (const sample of samples.instances)
      sample.setPresent(available);
  }

  Variants {
    id: samples
    model: root.enabled ? root.connectedDevices : []
    delegate: Scope {
      id: sample
      required property var modelData
      readonly property string devicePath: modelData?.dbusPath ?? ""
      property var dbm: null
      property bool present: true
      property int revision: 0

      function setPresent(value) {
        sample.present = value;
        sample.revision++;
        sample.dbm = null;
        if (value)
          Qt.callLater(sample.seed);
      }

      function seed() {
        if (!sample.present || !root.enabled || !sample.devicePath)
          return;
        const current = ++sample.revision;
        const reply = SystemBus.asyncCall({
                                            service: "org.bluez",
                                            path: sample.devicePath,
                                            iface: "org.freedesktop.DBus.Properties",
                                            member: "GetAll",
                                            arguments: [root.deviceInterface],
                                            signature: "s"
                                          });
        reply.finished.connect(function () {
          if (current === sample.revision && !reply.isError)
            sample.dbm = reply.value?.RSSI ?? null;
        });
      }

      function receiveRssi(args) {
        if (args[0] !== root.deviceInterface)
          return;
        if (args[1]?.RSSI !== undefined) {
          sample.revision++;
          sample.dbm = args[1].RSSI;
        } else if (args[2]?.includes("RSSI")) {
          sample.revision++;
          sample.dbm = null;
        }
      }

      DBusSignalWatcher {
        connection: SystemBus
        service: "org.bluez"
        path: sample.devicePath
        iface: "org.freedesktop.DBus.Properties"
        member: "PropertiesChanged"
        enabled: root.enabled && sample.present
        onReceived: (member, args) => sample.receiveRssi(args)
      }
      Component.onCompleted: Qt.callLater(sample.seed)
    }
  }
}
