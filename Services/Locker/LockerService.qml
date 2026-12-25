pragma Singleton
import DBus 1.0

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/LockerRequestKeys.js" as RequestKeys
import qs.Commons

// Lock actuation presence + universal lock state for the out-of-process
// lock screen (no-modes model, 2026-09-30 owner ruling):
//
// - contractAvailable — a persistent class-3 locker (aerial-lock) owns
//   app.atmosphera.Locker; name ownership selects signal invocation
//   (Lock()) over spawning.
// - locked — niri sets the session's logind LockedHint compositor-side
//   for ANY session-lock client (bundled config, swaylock class,
//   contract service). LogindLockObservation watches it; other compositors
//   do not publish it, so ask LockObservationService whether the session is
//   locked rather than reading this hint.
Singleton {
  id: root

  readonly property bool contractAvailable: _contractAvailable
  readonly property bool locked: logind.locked
  // The hint itself, or null while it is unknown: {locked, witnessed}. Without
  // "witnessed", a false one does not end a lock that was seen before.
  readonly property var lockedHintSample: logind.sample
  // Corroborating session state only, never a candidate's secure ack.
  readonly property bool lockedHintAvailable: logind.available

  property bool _contractAvailable: false
  signal sessionUnlocked

  // --- class-3 contract presence + invocation ---

  DBus {
    id: contract
    service: "app.atmosphera.Locker"
    path: "/app/atmosphera/Locker"
    iface: "app.atmosphera.Locker1"
    connection: SessionBus
    watchServiceStatus: true

    onServiceAvailableChanged: {
      if (serviceAvailable === root._contractAvailable)
        return; // dbusqml fires appear more than once per registration
      root._contractAvailable = serviceAvailable;
      if (serviceAvailable)
        Logger.i("LockerService", "contract locker appeared");
      else
        Logger.w("LockerService", "contract locker disappeared");
    }
  }

  // --- Locker1 v2 correlated observation (docs/locker1-contract.md) ---
  // Each owner lifetime has a fixed unique-destination subscription. Requests,
  // replies and signals carry that lifetime, never a mutable name's identity.
  readonly property string contractOwner: _contractOwner
  readonly property var contractObservations: _contractObservations
  property var _contractObservations: RequestKeys.empty()
  property string _contractOwner: ""
  property int _contractRevision: 0
  property var _contractSubscription: null
  signal contractObserved(string requestId)

  function _settle(reply, done) {
    if (!reply) {
      done(null);
      return;
    }
    var settled = false;
    var finish = function () {
      if (settled)
        return;
      settled = true;
      done(reply);
    };
    reply.finished.connect(finish);
    if (reply.isFinished)
      finish();
  }

  function _resolveOwner(done) {
    var revision = _contractRevision;
    root._settle(busDaemon.call("GetNameOwner", ["app.atmosphera.Locker"]), function (reply) {
      if (revision !== root._contractRevision) {
        done("", root._contractRevision);
        return;
      }
      var owner = reply && !reply.isError ? String(reply.value || "") : "";
      root._changeOwner(owner);
      done(owner, root._contractRevision);
    });
  }

  function _changeOwner(owner) {
    if (_contractOwner === owner)
      return;
    _contractRevision++;
    if (_contractSubscription) {
      _contractSubscription.enabled = false;
      _contractSubscription.destroy();
      _contractSubscription = null;
    }
    _contractOwner = owner;
    if (owner !== "")
      _contractSubscription = contractSubscription.createObject(root, {
                                                                  owner: owner,
                                                                  revision: _contractRevision
                                                                });
  }

  function _ownerCall(owner, revision, iface, member, args, signature, done) {
    if (owner !== _contractOwner || revision !== _contractRevision) {
      done(null);
      return;
    }
    var pending = SessionBus.asyncCall({
                                         service: owner,
                                         path: "/app/atmosphera/Locker",
                                         iface: iface,
                                         member: member,
                                         arguments: args,
                                         signature: signature,
                                         autoStart: false
                                       });
    _settle(pending, function (reply) {
      // A daemon round trip also fences a name change whose watcher delivery
      // has not run yet. A->B->A is rejected by the lifetime revision as well.
      root._resolveOwner(function (current, currentRevision) {
        done(current === owner && currentRevision === revision ? reply : null);
      });
    });
  }

  function _observe(owner, revision, requestId, event) {
    if (typeof requestId !== "string" || requestId === "" || owner !== _contractOwner || revision !== _contractRevision)
      return;
    var senders = RequestKeys.get(root._contractObservations, requestId, null);
    // A new name owner cannot overwrite facts already delivered by the owner
    // that accepted this request, especially its authenticated Unlocked.
    var entry = Object.assign({}, RequestKeys.get(senders, owner, null));
    entry.owner = owner;
    entry[event] = true;
    root._contractObservations = RequestKeys.put(root._contractObservations, requestId, RequestKeys.put(senders, owner, entry));
    contractObserved(requestId);
  }

  // What one owner has said about one request, or null.
  function contractObservation(requestId, owner) {
    return RequestKeys.get(RequestKeys.get(root._contractObservations, requestId, null), owner, null);
  }

  // Class-3 invocation. A v2 service receives the generation's request ID;
  // older services keep the original Lock(). complete({ok, owner, version}).
  function requestContract(requestId, complete) {
    if (!root._contractAvailable) {
      complete({
                 ok: false
               });
      return;
    }
    root._resolveOwner(function (owner, revision) {
      if (owner === "") {
        complete({
                   ok: false
                 });
        return;
      }
      root._ownerCall(owner, revision, "org.freedesktop.DBus.Properties", "Get", ["app.atmosphera.Locker1", "Version"], "ss", function (versionReply) {
        if (!versionReply) {
          complete({
                     ok: false
                   });
          return;
        }
        var value = versionReply && !versionReply.isError ? Number(versionReply.value) : 1;
        var version = Number.isInteger(value) && value >= 2 ? value : 1;
        root._ownerCall(owner, revision, "app.atmosphera.Locker1", version >= 2 ? "LockRequest" : "Lock", version >= 2 ? [requestId] : [], version >= 2 ? "s" : "", function (reply) {
          complete({
                     ok: !!reply && !reply.isError,
                     owner: owner,
                     version: version
                   });
        });
      });
    });
  }

  // Restart reconciliation: the service's own view of one request.
  function queryContract(requestId, complete) {
    if (!root._contractAvailable) {
      complete({
                 ok: false
               });
      return;
    }
    root._resolveOwner(function (owner, revision) {
      if (owner === "") {
        complete({
                   ok: false
                 });
        return;
      }
      root._ownerCall(owner, revision, "app.atmosphera.Locker1", "RequestState", [requestId], "s", function (reply) {
        complete({
                   ok: !!reply && !reply.isError,
                   owner: owner,
                   state: reply && !reply.isError ? String(reply.value) : ""
                 });
      });
    });
  }

  DBus {
    id: busDaemon
    service: "org.freedesktop.DBus"
    path: "/org/freedesktop/DBus"
    iface: "org.freedesktop.DBus"
    connection: SessionBus
    propertiesEnabled: false
    signalsEnabled: false
  }

  DBusServiceWatcher {
    service: "app.atmosphera.Locker"
    onOwnerChanged: (oldOwner, newOwner) => root._changeOwner(newOwner)
  }

  Component {
    id: contractSubscription
    DBusSignalWatcher {
      required property string owner
      required property int revision
      service: owner
      path: "/app/atmosphera/Locker"
      iface: "app.atmosphera.Locker1"
      member: ""
      onReceived: (member, args) => {
        if (member === "Secured" || member === "Unlocked")
          root._observe(owner, revision, args && args.length > 0 ? args[0] : "", member === "Secured" ? "secured" : "unlocked");
      }
    }
  }

  // --- LockedHint watch ---

  // The owner discovers the display-bound graphical session, not SSH/seat0,
  // and asks on every pump; the watch retries by itself once it has a session.
  readonly property string observedSession: logind.session
  readonly property bool observedSessionEnded: logind.ended
  readonly property bool sessionObserved: logind.available

  function observeSession(id) {
    logind.observe(id);
  }

  LogindLockObservation {
    id: logind
    onLockedChanged: Logger.i("LockerService", locked ? "locked" : available ? "unlocked" : "lock hint lost")
    onUnlocked: root.sessionUnlocked()
  }

  function init() {
    Logger.i("LockerService", "Service started");
  }
}
