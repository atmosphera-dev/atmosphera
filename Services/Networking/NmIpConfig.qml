pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import "NmIpAddress.js" as IpAddress

Scope {
  id: root
  required property string owner
  required property string path
  required property bool ipv6
  readonly property var facts: ({
                                  path: path,
                                  Gateway: transport.facts.Gateway || "",
                                  addresses: (transport.facts.AddressData || []).filter(a => a.address).map(a => a.address),
                                  nameservers: IpAddress.nameservers(ipv6, ipv6 ? transport.facts.Nameservers : transport.facts.NameserverData)
                                })
  signal changed
  signal failed(string message)
  onFactsChanged: changed()
  NmDevice.Interface {
    id: transport
    owner: root.owner
    path: root.path
    iface: "org.freedesktop.NetworkManager.IP" + (root.ipv6 ? "6" : "4") + "Config"
    fields: ["AddressData", "Gateway", root.ipv6 ? "Nameservers" : "NameserverData"]
    onFailed: message => root.failed(message)
  }
  function reconcile() {
    transport.reconcile();
  }
  function retire() {
    transport.retire();
  }
}
