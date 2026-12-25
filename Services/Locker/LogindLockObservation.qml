import DBus 1.0
import QtQuick
import Quickshell
import "../../Helpers/LogindLockObservation.js" as Observation

// Watches one session's logind LockedHint for as long as that session object,
// its logind process and the bus last. Losing any of them makes the value
// unknown; it is never reported as an unlock.
Scope {
  id: root

  readonly property string session: _session
  // The current sample, or null without one. One value, so that losing it can
  // never look like "available and false" halfway through an update.
  readonly property var hint: _path !== "" && _seen.available ? _seen.locked : null
  // The hint and whether this logind can speak for earlier locks, again as one value.
  readonly property var sample: _path !== "" && _seen.available ? {
                                                                    locked: _seen.locked,
                                                                    witnessed: _seen.witnessed
                                                                  } : null
  // logind gives no receipt for the watch itself, only samples.
  readonly property bool available: hint !== null
  readonly property bool locked: hint === true
  // logind removed the session object, so a lock seen on it is over as well.
  readonly property bool ended: _ended

  signal unlocked

  property string _session: ""
  property string _owner: ""
  property string _path: ""
  property bool _ended: false
  property var _seen: Observation.initial()
  // Replies carry the attachment they were asked under.
  property int _attachment: 0
  property bool _reading: false
  property int _retryDelay: 1000

  function observe(id) {
    if (id === "" || id === _session)
      return;
    detach();
    _ended = false;
    _session = id;
    attach();
  }

  function detach() {
    _attachment++;
    retry.stop();
    _path = "";
    _owner = "";
    _reading = false;
    _seen = Observation.initial();
  }

  function retryLater() {
    if (_session === "" || !SystemBus.connected || retry.running)
      return;
    retry.interval = _retryDelay;
    _retryDelay = Math.min(_retryDelay * 2, 30000);
    retry.start();
  }

  function resume() {
    if (_path === "")
      attach();
    else
      read();
  }

  function ask(service, path, iface, member, signature, args, done) {
    const attachment = _attachment;
    const reply = SystemBus.asyncCall({
                                        service: service,
                                        path: path,
                                        iface: iface,
                                        member: member,
                                        signature: signature,
                                        arguments: args,
                                        autoStart: false
                                      });
    let answered = false;
    const finish = () => {
      if (answered || !root || attachment !== root._attachment)
        return;
      answered = true;
      done(reply);
    };
    reply.finished.connect(finish);
    if (reply.isFinished)
      finish();
  }

  function attach() {
    detach();
    ask("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetNameOwner", "s", ["org.freedesktop.login1"], owner => {
      if (owner.isError || !owner.value) {
        root.retryLater();
        return;
      }
      root._owner = String(owner.value);
      root.ask(root._owner, "/org/freedesktop/login1", "org.freedesktop.login1.Manager", "GetSession", "s", [root._session], found => {
        const path = found.isError ? "" : String(found.value || "");
        if (!path.startsWith("/")) {
          root.retryLater();
          return;
        }
        // Watch first, then read: a change in between is not missed.
        root._ended = false;
        root._path = path;
        root.read();
      });
    });
  }

  function read() {
    if (_reading)
      return;
    _reading = true;
    const askedAt = _seen.sequence;
    ask(_owner, _path, "org.freedesktop.DBus.Properties", "Get", "ss", [Observation.SESSION_INTERFACE, "LockedHint"], reply => {
      root._reading = false;
      const seen = Observation.answered(root._seen, askedAt, !reply.isError, reply.value);
      if (!seen) {
        // Superseded. Ask again only if the newer signal gave no value.
        if (root._seen.read)
          root.read();
        return;
      }
      root.publish(seen);
      if (seen.read)
        root.retryLater();
    });
  }

  function publish(seen) {
    _seen = seen;
    if (seen.available)
      _retryDelay = 1000;
    if (seen.unlocked)
      unlocked();
  }

  DBusSignalWatcher {
    connection: SystemBus
    service: root._owner
    path: root._path
    iface: "org.freedesktop.DBus.Properties"
    member: "PropertiesChanged"
    enabled: root._path !== ""
    onReceived: (member, args) => {
      const seen = Observation.signalled(root._seen, args[0], args[1], args[2]);
      if (!seen)
        return;
      root.publish(seen);
      if (seen.read)
        root.read();
    }
  }

  DBusSignalWatcher {
    connection: SystemBus
    service: root._owner
    path: "/org/freedesktop/login1"
    iface: "org.freedesktop.login1.Manager"
    member: "SessionRemoved"
    enabled: root._path !== ""
    onReceived: (member, args) => {
      if (args[0] !== root._session || String(args[1]) !== root._path)
        return;
      root.detach();
      root._ended = true;
      root.retryLater();
    }
  }

  DBusSignalWatcher {
    connection: SystemBus
    service: "org.freedesktop.DBus"
    path: "/org/freedesktop/DBus"
    iface: "org.freedesktop.DBus"
    member: "NameOwnerChanged"
    enabled: root._session !== ""
    onReceived: (member, args) => {
      if (args[0] !== "org.freedesktop.login1" || args[2] === root._owner)
        return;
      root.detach();
      if (args[2])
        root.attach();
    }
  }

  // This connection never comes back, so there is nothing left to retry on.
  Connections {
    target: SystemBus
    function onDisconnected() {
      root.detach();
    }
  }

  Timer {
    id: retry
    onTriggered: root.resume()
  }
}
