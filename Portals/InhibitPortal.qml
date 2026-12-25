// xdg-desktop-portal backend for org.freedesktop.impl.portal.Inhibit (v3).
//
// Serves Inhibit, CreateMonitor and QueryEndResponse on the session bus
// under org.freedesktop.impl.portal.desktop.atmosphera, discovered via
// Portals/atmosphera.portal. Inhibit requests are granted and mapped
// onto IdleInhibitorService (Wayland idle-inhibit, systemd-inhibit
// fallback) — which blocks idle-triggered lock and idle-triggered
// suspend but never manual suspend/logout. CreateMonitor sessions emit
// StateChanged snapshots; screensaver-active mirrors the shell lock
// screen, session-state is always 1 (Running) because nothing on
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

  // Request handle and monitor session handle, each to its live InhibitEntry.
  property var activeRequests: ({})
  property var activeSessions: ({})
  property int _grants: 0

  // The lock screen is the shell's screensaver equivalent. Lock state
  // is the compositor-side LockedHint (covers every locker class,
  // swaylock included); the in-process flag is the degraded fallback
  // while the logind watch has not converged.
  readonly property bool screensaverActive: LockerService.lockedHintAvailable ? LockerService.locked : (PanelService.lockScreen ? PanelService.lockScreen.active : false)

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
      root.beginMonitor(String(handle), String(sessionHandle), appId, adaptor.holdReply());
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
  function admit(kind, handle, sessionHandle, appId, caller) {
    if (!caller.startsWith(":") || !SessionBus.connected) {
      Logger.w("InhibitPortal", "Refused", kind, "without a caller:", handle);
      return null;
    }
    if (root.activeRequests[handle] || (sessionHandle !== "" && root.activeSessions[sessionHandle])) {
      Logger.w("InhibitPortal", "Refused", kind, "for a handle in use:", handle);
      return null;
    }
    const entry = entryFactory.createObject(root, {
                                              "kind": kind,
                                              "requestPath": handle,
                                              "sessionPath": sessionHandle,
                                              "caller": caller,
                                              "appId": appId,
                                              "inhibitorId": "portal:" + handle + "#" + (++root._grants)
                                            });
    if (!entry)
      return null;
    entry.retired.connect(() => root.forget(entry));
    root.activeRequests = Object.assign({}, root.activeRequests, {
                                          [handle]: entry
                                        });
    if (sessionHandle !== "")
      root.activeSessions = Object.assign({}, root.activeSessions, {
                                            [sessionHandle]: entry
                                          });
    if (entry.complete)
      return entry;
    Logger.w("InhibitPortal", "Refused", kind, "for a caller that has left:", handle);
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

  function releaseAll() {
    for (const entry of Object.values(root.activeRequests))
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

  function beginMonitor(handle, sessionHandle, appId, reply) {
    const entry = root.admit("monitor", handle, sessionHandle, appId, reply.callerService());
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
