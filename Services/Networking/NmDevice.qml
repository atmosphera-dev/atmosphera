// Interface is reused by sibling records and captures no outer IDs. Bound
// inline components cannot be instantiated from another QML file (Qt contract).
pragma ComponentBehavior: Unbound

import QtQml.Models
import QtQuick
import Quickshell
import "../../Helpers" as Helpers

// Retained device bundle. Linked facts are inputs, never child-object reads.
Scope {
  id: root
  required property string owner
  required property string path
  property bool live: true
  property var activeFacts: ({})
  property var accessPointFacts: ({})
  property var ip4Facts: ({})
  property var ip6Facts: ({})
  readonly property var references: ({
                                       active: core.facts.ActiveConnection || "/",
                                       ip4: core.facts.Ip4Config || "/",
                                       ip6: core.facts.Ip6Config || "/",
                                       accessPoint: wireless.object ? wireless.object.facts.ActiveAccessPoint || "/" : "/",
                                       accessPoints: wireless.object ? wireless.object.facts.AccessPoints || [] : []
                                     })
  readonly property var facts: {
    var c = core.facts, w = wireless.object ? wireless.object.facts : {}, e = wired.object ? wired.object.facts : {};
    var connected = c.State === 100, ap = accessPointFacts;
    var frequency = ap.Frequency || 0;
    return {
      path: path,
      ready: core.ready,
      ifname: c.Interface || "",
      deviceType: c.DeviceType || 0,
      nmState: c.State || 0,
      connected: connected,
      hwAddr: c.HwAddress || "",
      connectionName: connected ? activeFacts.Id || "" : "",
      activeConnection: references.active,
      speed: connected && e.Speed ? e.Speed + " Mbps" : "",
      rate: connected && w.Bitrate ? Math.round(w.Bitrate / 100) / 10 + " Mbit/s" : "",
      ipv4: connected ? (ip4Facts.addresses || [])[0] || "" : "",
      gateway4: connected ? ip4Facts.Gateway || "" : "",
      dns4: connected ? ip4Facts.nameservers || [] : [],
      ipv6: connected ? ip6Facts.addresses || [] : [],
      gateway6: connected && ip6Facts.Gateway ? [ip6Facts.Gateway] : [],
      dns6: connected ? ip6Facts.nameservers || [] : [],
      activeAccessPoint: references.accessPoint,
      accessPoints: references.accessPoints,
      lastScan: w.LastScan === undefined ? -1 : Number(w.LastScan),
      wifiSignal: connected && ap.Strength !== undefined ? String(ap.Strength) : "",
      wifiBand: !connected || !frequency ? "" : frequency >= 5925 && frequency < 7125 ? "6 GHz" : frequency >= 5150 && frequency < 5925 ? "5 GHz" : frequency >= 2400 && frequency < 2500 ? "2.4 GHz" : frequency + " MHz",
      wifiChannel: connected && frequency ? String(root.channel(frequency) || "") : "",
      wifiWidth: connected && ap.Bandwidth ? ap.Bandwidth + " MHz" : ""
    };
  }
  signal changed
  signal failed(string message)
  onFactsChanged: changed()
  function channel(frequency) {
    if (frequency === 2484)
      return 14;
    if (frequency >= 2412 && frequency <= 2472)
      return Math.round((frequency - 2407) / 5);
    if (frequency >= 5000 && frequency <= 5900)
      return Math.round((frequency - 5000) / 5);
    if (frequency >= 5955 && frequency <= 7115)
      return Math.round((frequency - 5950) / 5);
    return 0;
  }
  function reconcile() {
    core.reconcile();
    if (wired.object)
      wired.object.reconcile();
    if (wireless.object)
      wireless.object.reconcile();
  }
  function requestScan(done) {
    if (!wireless.object) {
      done({
             ok: false,
             error: "Wireless device unavailable"
           });
      return;
    }
    wireless.object.invoke("RequestScan", [
                             {}
                           ], done);
  }
  function retire() {
    live = false;
    core.retire();
    if (wired.object)
      wired.object.retire();
    if (wireless.object)
      wireless.object.retire();
  }
  Interface {
    id: core
    owner: root.owner
    path: root.path
    iface: "org.freedesktop.NetworkManager.Device"
    fields: ["Interface", "DeviceType", "State", "HwAddress", "ActiveConnection", "Ip4Config", "Ip6Config"]
    onEventReceived: function (member, args) {
      if (member === "StateChanged")
        core.apply({
                     State: args[0]
                   });
    }
    onFailed: message => root.failed(message)
  }
  Instantiator {
    id: wired
    model: 1
    active: root.live && core.facts.DeviceType === 1
    delegate: Interface {
      owner: root.owner
      path: root.path
      iface: "org.freedesktop.NetworkManager.Device.Wired"
      fields: ["Speed", "Carrier"]
      onFailed: message => root.failed(message)
    }
  }
  Instantiator {
    id: wireless
    model: 1
    active: root.live && core.facts.DeviceType === 2
    delegate: Interface {
      id: wifi
      owner: root.owner
      path: root.path
      iface: "org.freedesktop.NetworkManager.Device.Wireless"
      fields: ["Bitrate", "ActiveAccessPoint", "AccessPoints", "LastScan"]
      signatures: ({
                     RequestScan: "a{sv}"
                   })
      onEventReceived: function (member, args) {
        if (member === "AccessPointAdded" || member === "AccessPointRemoved")
          wifi.membership("AccessPoints", args[0], member === "AccessPointAdded");
      }
      onFailed: message => root.failed(message)
    }
  }

  // The shared retained interface, with NetworkManager's values normalized.
  component Interface: Helpers.DBusInterfaceRecord {
    label: "NetworkManager"
    // dbusqml preserves a native object-path inside a variant as a boxed
    // value, unlike paths decoded inside ao. Normalize identity once here.
    normalize: (name, value) => {
      if (["Connection", "ActiveConnection", "Ip4Config", "Ip6Config", "ActiveAccessPoint"].indexOf(name) !== -1)
        return String(value || "/");
      if (["Devices", "ActiveConnections", "AccessPoints"].indexOf(name) !== -1)
        return Array.from(value || []).map(path => String(path));
      return value;
    }
  }
}
