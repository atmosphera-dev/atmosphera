// xdg-desktop-portal backend for org.freedesktop.impl.portal.Inhibit (v3).
//
// Serves Inhibit, CreateMonitor and QueryEndResponse on the session bus
// under org.freedesktop.impl.portal.desktop.atmosphera, discovered via
// Portals/atmosphera.portal. Inhibit requests are granted and mapped
// onto IdleInhibitorService (Wayland idle-inhibit, systemd-inhibit
// fallback) — which blocks idle-triggered lock and idle-triggered
// suspend but never manual suspend/logout. CreateMonitor sessions emit
// StateChanged snapshots; screensaver-active is the observed session
// lock, session-state is always 1 (Running) because nothing on
// niri+logind emits Query End/Ending. Each granted call is an InhibitEntry
// that ends with its Close, its caller, this backend's name or the bus.
//
// NOTE: keep curly braces OUT of comments in this file — the quickshell
// qmlscanner mishandles braces inside comments and silently breaks
// singleton instantiation (quickshell bug; observed on quickshell 0.3.1).

pragma Singleton
import DBus 1.0
import DBus 1.0 as DBusQML

import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Locker
import qs.Services.Power
import qs.Services.UI

Singleton {
  id: root

  // Inhibit request handle and monitor session handle, each to its live InhibitEntry.
  property var activeRequests: ({})
  property var activeSessions: ({})
  property int _grants: 0

  // The lock screen is the shell's screensaver equivalent. A preview is
  // not a lock. The wire has no "unknown": a lock lasts until its unlock is seen.
  readonly property bool screensaverActive: LockObservationService.held

  function init() {
    Logger.i("InhibitPortal", "Interface exported");
  }

  DBusAdaptor {
    id: adaptor
    path: "/org/freedesktop/portal/desktop"
    captureSubtree: true
    iface: "org.freedesktop.impl.portal.Inhibit"
    connection: SessionBus

    function inhibit(handle, appId, window, flags, options) {
      // A void reply makes the daemon emit the frontend Response(0).
      root.beginInhibit(String(handle), appId, options, adaptor.holdReply());
    }

    function createMonitor(handle, sessionHandle, appId, window) {
      // The reply is shaped (u) by the bundled dbusqml Inhibit catalog
      // (>= 0.9.0), so a plain number is enough, no gadget.
      // The request ends with this reply, so its handle is never taken. Held, it
      // could keep an inhibit that comes later from using it.
      root.beginMonitor(String(sessionHandle), appId, adaptor.holdReply());
    }

    function queryEndResponse(sessionHandle) {
      // No session manager on niri emits Query End, so a well-formed
      // client can never have an ack to send us. Accept and log.
      Logger.d("InhibitPortal", "QueryEndResponse:", sessionHandle);
    }
  }

  function appLabel(appId) {
    if (appId && appId !== "") {
      try {
        if (typeof DesktopEntries !== "undefined" && DesktopEntries.heuristicLookup) {
          var entry = DesktopEntries.heuristicLookup(appId);
          if (entry && entry.name)
            return entry.name;
        }
      } catch (e) {}
      return appId;
    }
    return I18n.tr("toast.inhibit.unknown-app");
  }

  function hasInhibitForApp(appId) {
    return Object.values(root.activeRequests).some(entry => entry.kind === "inhibit" && entry.appId === appId);
  }

  // --- Ownership ---

  // Null when the call cannot be owned: no live caller, or a handle in use.
  // An inhibit owns its request handle, a monitor only its session handle; the
  // other one is empty.
  function admit(kind, handle, sessionHandle, appId, caller) {
    const path = handle || sessionHandle;
    if (!caller.startsWith(":") || !SessionBus.connected) {
      Logger.w("InhibitPortal", "Refused", kind, "without a caller:", path);
      return null;
    }
    if (kind === "monitor" ? root.activeSessions[path] : root.activeRequests[path]) {
      Logger.w("InhibitPortal", "Refused", kind, "for a handle in use:", path);
      return null;
    }
    const entry = entryFactory.createObject(root, {
                                              "kind": kind,
                                              "requestPath": handle,
                                              "sessionPath": sessionHandle,
                                              "caller": caller,
                                              "appId": appId,
                                              "inhibitorId": "portal:" + path + "#" + (++root._grants)
                                            });
    if (!entry)
      return null;
    entry.retired.connect(() => root.forget(entry));
    if (kind === "monitor")
      root.activeSessions = Object.assign({}, root.activeSessions, {
                                            [path]: entry
                                          });
    else
      root.activeRequests = Object.assign({}, root.activeRequests, {
                                            [path]: entry
                                          });
    if (entry.complete)
      return entry;
    Logger.w("InhibitPortal", "Refused", kind, "for a caller that has left:", path);
    entry.retire();
    return null;
  }

  function without(map, key, entry) {
    if (map[key] !== entry)
      return map;
    const rest = Object.assign({}, map);
    delete rest[key];
    return rest;
  }

  function forget(entry) {
    root.activeRequests = root.without(root.activeRequests, entry.requestPath, entry);
    root.activeSessions = root.without(root.activeSessions, entry.sessionPath, entry);
    if (IdleInhibitorService.activeInhibitors.includes(entry.inhibitorId))
      IdleInhibitorService.removeInhibitor(entry.inhibitorId);
    entry.destroy();
  }

  function liveEntries() {
    return Object.values(root.activeRequests).concat(Object.values(root.activeSessions));
  }

  function releaseAll() {
    for (const entry of root.liveEntries())
      entry.retire();
  }

  // --- Inhibit ---

  function beginInhibit(handle, appId, options, reply) {
    const reason = (options && options.reason !== undefined) ? String(options.reason) : "";
    const firstForApp = !root.hasInhibitForApp(appId);
    const entry = root.admit("inhibit", handle, "", appId, reply.callerService());
    if (!entry || !IdleInhibitorService.addInhibitor(entry.inhibitorId, reason !== "" ? reason : root.appLabel(appId))) {
      if (entry)
        entry.retire();
      reply.sendError("org.freedesktop.portal.Error.Failed", "Cannot hold this inhibit request");
      return;
    }
    reply.send();
    if (firstForApp)
      root.toastGranted(appId, reason);
  }

  function toastGranted(appId, reason) {
    var app = root.appLabel(appId);
    var body = reason !== "" ? I18n.tr("toast.inhibit.description-reason", {
                                         "app": app,
                                         "reason": reason
                                       }) : I18n.tr("toast.inhibit.description", {
                                                      "app": app
                                                    });
    ToastService.showNotice(I18n.tr("tooltips.keep-awake"), body, "keep-awake-on");
  }

  // --- CreateMonitor / StateChanged ---

  function beginMonitor(sessionHandle, appId, reply) {
    const entry = root.admit("monitor", "", sessionHandle, appId, reply.callerService());
    if (!entry) {
      reply.send(2);
      return;
    }
    reply.send(0);
    // Initial snapshot, mirroring the gtk backend. Deferred one tick so
    // the reply is dispatched first: the daemon cannot route a
    // StateChanged for a session it has not finished exporting.
    Qt.callLater(function () {
      root.emitState(entry);
    });
  }

  // Takes the entry, not its handle: the handle may belong to a newer session.
  function emitState(entry) {
    if (!entry || !entry.live)
      return;
    // session-state is always 1 (Running): nothing on niri+logind
    // emits Query End / Ending. The plain string handle is typed o at
    // emission by the bundled Inhibit catalog's declared signal types
    // (0.9.1 D4: the declaration wins over a mismatched gadget anyway).
    // variant(1,"u") stays — vardict payloads type by content.
    adaptor.emitSignal("StateChanged", [entry.sessionPath, ({
                                                              "screensaver-active": root.screensaverActive,
                                                              "session-state": new DBusQML.variant(1, "u")
                                                            })]);
  }

  onScreensaverActiveChanged: {
    for (const entry of Object.values(root.activeSessions))
      root.emitState(entry);
  }

  Component {
    id: entryFactory
    InhibitEntry {}
  }

  // The transport never reconnects, so nothing could close these any more.
  Connections {
    target: SessionBus
    function onDisconnected() {
      root.releaseAll();
    }
  }

  // Anti-leak on shell live-reload: a reloaded singleton's Request
  // adaptors vanish, so its inhibitors could never be released.
  Component.onDestruction: root.releaseAll()
}
