pragma ComponentBehavior: Bound

import DBus 1.0
import DBus 1.0 as DBusQML
import QtQuick
import Quickshell
import "../../Helpers/PowerProfileChoices.js" as Choices
import qs.Commons
import qs.Services.Networking

// What the running power profile daemon offers and has selected. A selection
// counts once the daemon reports it, never because the shell asked for it.
Scope {
  id: root

  readonly property string service: "org.freedesktop.UPower.PowerProfiles"
  readonly property string objectPath: "/org/freedesktop/UPower/PowerProfiles"

  // Replaced as a whole, so choices never mix with another daemon's selection.
  property var snapshot: ({
                            choices: [],
                            active: Choices.UNKNOWN
                          })
  readonly property bool ready: snapshot.choices.includes(snapshot.active)

  // The same daemon moved from one known profile to another.
  signal switched(int profile)

  property string _owner: ""
  property int _resolution: 0
  property int _lastActive: Choices.UNKNOWN
  // Accepted requests in order; the first one is in flight.
  property var _requests: []
  property bool _sending: false

  function request(profile, done) {
    if (!ready || !snapshot.choices.includes(profile))
      return false;
    _requests = _requests.concat([
                                   {
                                     profile: profile,
                                     done: done || null
                                   }
                                 ]);
    dispatch();
    return true;
  }

  // Where the last accepted request leads, so quick clicks add up.
  function target() {
    return _requests.length > 0 ? _requests[_requests.length - 1].profile : snapshot.active;
  }

  function dispatch() {
    if (_sending || _requests.length === 0)
      return;
    _sending = true;
    const request = _requests[0];
    if (!snapshot.choices.includes(request.profile)) {
      settle(request, "profile is no longer available");
      return;
    }
    ask("Set", "ssv", [service, "ActiveProfile", new DBusQML.variant(Choices.toWire(request.profile), "s")], request, reply => {
      if (reply.isError)
        root.settle(request, reply.error.message);
      else
        root.readBack(request);
    });
  }

  function readBack(request) {
    const record = facts.item;
    const revision = record.revision;
    ask("Get", "ss", [service, "ActiveProfile"], request, reply => {
      if (reply.isError) {
        root.settle(request, reply.error.message);
        return;
      }
      // A change signalled since the read was sent is newer than its answer.
      if (record.revision === revision)
        record.apply({
                       ActiveProfile: reply.value
                     });
      root.settle(request, root.snapshot.active === request.profile ? "" : "another profile is active");
    });
  }

  function ask(member, signature, args, request, done) {
    const reply = SystemBus.asyncCall({
                                        service: _owner,
                                        path: objectPath,
                                        iface: "org.freedesktop.DBus.Properties",
                                        member: member,
                                        signature: signature,
                                        arguments: args,
                                        autoStart: false
                                      });
    let answered = false;
    const finish = () => {
      // Requests end with their daemon; its late replies mean nothing.
      if (answered || !root || root._requests[0] !== request)
        return;
      answered = true;
      done(reply);
    };
    reply.finished.connect(finish);
    if (reply.isFinished)
      finish();
  }

  function settle(request, error) {
    _requests = _requests.slice(1);
    _sending = false;
    if (error !== "")
      Logger.w("PowerProfile", "Could not select", Choices.toKey(request.profile) + ":", error);
    if (request.done)
      request.done({
                     ok: error === "",
                     error: error
                   });
    dispatch();
  }

  function resolveOwner() {
    const resolution = _resolution;
    SystemBus.asyncCall({
                          service: "org.freedesktop.DBus",
                          path: "/org/freedesktop/DBus",
                          iface: "org.freedesktop.DBus",
                          member: "GetNameOwner",
                          signature: "s",
                          arguments: [service]
                        }, owner => {
                          if (resolution === root._resolution)
                            root.changeOwner(String(owner));
                        }, () => {});
  }

  function changeOwner(owner) {
    _resolution++;
    if (owner === _owner)
      return;
    const dropped = _requests;
    _requests = [];
    _sending = false;
    if (facts.item)
      facts.item.retire();
    _owner = "";
    _lastActive = Choices.UNKNOWN;
    project();
    _owner = owner;
    for (const request of dropped)
      if (request.done)
        request.done({
                       ok: false,
                       error: "power profile service changed"
                     });
  }

  function project() {
    const seen = facts.item ? facts.item.facts : {};
    const next = {
      choices: Choices.supported(seen.Profiles),
      active: Choices.fromWire(seen.ActiveProfile)
    };
    if (JSON.stringify(next) === JSON.stringify(snapshot))
      return;
    snapshot = next;
    if (!ready || next.active === _lastActive)
      return;
    const known = _lastActive !== Choices.UNKNOWN;
    _lastActive = next.active;
    if (known)
      switched(next.active);
  }

  Loader {
    id: facts
    active: root._owner !== ""
    // The shared retained-interface record; one per daemon lifetime.
    sourceComponent: NmDevice.Interface {
      owner: root._owner
      path: root.objectPath
      iface: root.service
      fields: ["Profiles", "ActiveProfile"]
      onFactsChanged: root.project()
      onFailed: message => Logger.w("PowerProfile", message)
    }
  }

  DBusSignalWatcher {
    connection: SystemBus
    service: "org.freedesktop.DBus"
    path: "/org/freedesktop/DBus"
    iface: "org.freedesktop.DBus"
    member: "NameOwnerChanged"
    onReceived: (member, args) => {
      if (args[0] === root.service)
        root.changeOwner(String(args[2] || ""));
    }
  }

  Connections {
    target: SystemBus
    function onDisconnected() {
      root.changeOwner("");
    }
  }

  Component.onCompleted: resolveOwner()
}
