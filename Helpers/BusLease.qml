pragma ComponentBehavior: Bound
import DBus 1.0
import QtQuick
import Quickshell
import "AsyncLease.js" as AsyncLease
import "OwnedProcess.js" as OwnedProcess

Scope {
  id: root

  required property var bus
  required property string service
  required property string kind

  signal failed(string error)

  readonly property var state: _state
  property var _state: ({
                          phase: "idle",
                          error: ""
                        })
  property string _peer: ""
  property int _ownerRevision: 0
  property string _path: ""
  property var _wanted: null

  readonly property var _lease: AsyncLease.create({
                                                    acquire: root.acquire,
                                                    release: root.release,
                                                    changed: root.publish
                                                  })

  function publish(snapshot) {
    _state = snapshot;
  }

  function setWanted(path, spec) {
    _path = path;
    _wanted = spec;
    reconcile();
  }

  function reconcile() {
    const endpoint = _peer && _path && bus.connected ? {
                                                         key: _peer + _path,
                                                         peer: _peer,
                                                         path: _path
                                                       } : null;
    _lease.update(endpoint, _wanted);
  }

  function getOwner() {
    const revision = _ownerRevision;
    root.bus.asyncCall({
                         service: "org.freedesktop.DBus",
                         path: "/org/freedesktop/DBus",
                         iface: "org.freedesktop.DBus",
                         member: "GetNameOwner",
                         signature: "s",
                         arguments: [service]
                       }, function resolved(peer) {
                         if (revision === root._ownerRevision)
                           root.selectPeer(String(peer));
                       }, function unavailable() {});
  }

  function selectPeer(peer) {
    _peer = peer;
    reconcile();
  }

  function observeName(args) {
    if (args[0] === service) {
      _ownerRevision++;
      selectPeer(args[2]);
    }
  }

  function disconnected() {
    _ownerRevision++;
    selectPeer("");
  }

  function acquire(ticket, endpoint, spec, settle) {
    const command = ["python3", "-B", Quickshell.shellDir + "/Scripts/python/desktop-bus-lease.py", kind, endpoint.peer, endpoint.path];
    if (spec.reason !== undefined)
      command.push("--", spec.reason);
    let child;
    let issue = "";

    function receive(line) {
      let event;
      try {
        event = JSON.parse(line);
      } catch (error) {
        root.failed("Invalid lease worker receipt: " + error);
        return;
      }
      if (event.event === "held") {
        settle("held", child);
      } else if (event.event === "error") {
        issue = event.message;
        root.failed(issue);
        settle("unknown", issue);
      }
    }

    function exited(error) {
      if (error && !issue)
        root.failed(error);
      // The receipt is advisory; the exact child's terminal exit establishes
      // private sender closure even when no reply, or no receipt, was delivered.
      root._lease.resourceGone(ticket, issue || error || "Lease worker exited");
    }

    try {
      child = OwnedProcess.open(root, command, receive, exited);
    } catch (error) {
      root.failed(String(error));
      settle("gone", String(error));
      return null;
    }
    return function withdraw() {
      child.stdinEnabled = false;
    };
  }

  function release(ticket, endpoint, child, settle) {
    child.stdinEnabled = false;
  }

  DBusSignalWatcher {
    connection: root.bus
    service: "org.freedesktop.DBus"
    path: "/org/freedesktop/DBus"
    iface: "org.freedesktop.DBus"
    member: "NameOwnerChanged"
    onReceived: (member, args) => root.observeName(args)
  }

  Connections {
    target: root.bus
    function onDisconnected() {
      root.disconnected();
    }
    function onConnectedChanged() {
      if (root.bus.connected)
        root.getOwner();
    }
  }

  Component.onCompleted: Qt.callLater(root.getOwner)
  // Normal retirement may close stdin explicitly. Reload shuts down the old
  // engine, so pipe and private sender lifetimes are the final fence.
  Component.onDestruction: _lease.retire()
}
