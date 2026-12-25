// One granted Inhibit or CreateMonitor call and everything it owns: the
// adaptors at its paths and the watch on the caller that made it. Retiring an
// entry touches only that entry, never whatever later reuses its paths.
//
// NOTE: keep curly braces OUT of comments in this file, as in InhibitPortal.
import DBus 1.0
import QtQuick
import Quickshell
import qs.Commons

Scope {
  id: entry

  required property string kind
  // An inhibit has a request, a monitor a session. The other path is empty.
  required property string requestPath
  required property string sessionPath
  required property string caller
  required property string appId
  // Unique per grant, so a reused handle never meets an older grant's token.
  required property string inhibitorId

  readonly property bool live: !_retired
  property bool _retired: false
  // The watcher reports a caller that is already gone only through registered.
  readonly property bool complete: callerWatch.registered && (sessionPath === "" ? request.item !== null : session.item !== null)

  signal retired

  function retire() {
    if (_retired)
      return;
    _retired = true;
    // Free the paths now: destruction is deferred, reuse need not be.
    (request.item as DBusAdaptor)?.unregister();
    (session.item as DBusAdaptor)?.unregister();
    retired();
  }

  Loader {
    id: request
    active: entry.requestPath !== ""
    sourceComponent: DBusAdaptor {
      path: entry.requestPath
      iface: "org.freedesktop.impl.portal.Request"
      connection: SessionBus
      allowedSender: entry.caller

      function close() {
        entry.retire();
      }
    }
  }

  Loader {
    id: session
    active: entry.sessionPath !== ""
    sourceComponent: DBusAdaptor {
      // Spec-declared interface version (Session has never evolved). The
      // daemon calls GetAll here, so keep bookkeeping out of this object.
      // The bundled catalog types it u at introspection and Get/GetAll.
      readonly property int version: 1

      path: entry.sessionPath
      iface: "org.freedesktop.impl.portal.Session"
      connection: SessionBus
      allowedSender: entry.caller

      function close() {
        entry.retire();
      }
    }
  }

  DBusServiceWatcher {
    id: callerWatch
    connection: SessionBus
    service: entry.caller
    onOwnerChanged: (oldOwner, newOwner) => {
      if (oldOwner && oldOwner !== newOwner) {
        Logger.i("InhibitPortal", "Caller left, releasing", entry.kind, entry.requestPath || entry.sessionPath);
        entry.retire();
      }
    }
  }
}
