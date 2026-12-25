pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Io
import "../../../Services/Networking/NmIpAddress.js" as IpAddress
import qs.Helpers as Helpers
import qs.Services.Networking

ShellRoot {
  id: root
  property var operations: []
  property var retryEvents: []
  property var refreshControl: ({})
  property int fenceRequested: 0
  property int fenceCompleted: 0
  property var ipSettlements: []
  function readSnapshot(record) {
    return {
      live: record.live,
      reading: record.reading,
      dirtyAgain: record.dirtyAgain,
      pending: record.readRetry.pending,
      nextDelay: record.readRetry.nextDelay
    };
  }
  function readDiagnostics() {
    var profiles = {}, ips = {};
    for (var path in NmState._profiles)
      profiles[path] = readSnapshot(NmState._profiles[path]);
    for (var key in NmState._ips)
      ips[key] = readSnapshot(NmState._ips[key].nmTestTransport);
    return {
      profiles: profiles,
      ips: ips,
      list: NmState._session ? {
                                 pending: NmState._session.readRetry.pending,
                                 reading: NmState._profilesReading,
                                 nextDelay: NmState._session.readRetry.nextDelay
                               } : null,
      manager: NmState._session ? readSnapshot(NmState._session.manager) : null,
      refreshPending: NmState.refreshPending,
      queued: NmState._queuedProfileRefresh !== null
    };
  }
  function observeIp(key) {
    ipSettlements = [];
    var record = NmState._ips[key].nmTestTransport;
    record.seeded.connect(function () {
      root.ipSettlements = root.ipSettlements.concat([
                                                       {
                                                         facts: Object.assign({}, record.facts),
                                                         read: root.readSnapshot(record)
                                                       }
                                                     ]);
    });
  }
  Component {
    id: retryFactory
    Helpers.DBusReadRetry {
      live: true
      onRetryRequested: root.retryEvents.push({
                                                pending: pending,
                                                nextDelay: nextDelay
                                              })
    }
  }
  // Fixture-only transport endpoints installed in the staged source by the
  // runner. The record's actual reconcile/invalidate/revision logic is intact.
  Component {
    id: replyFactory
    QtObject {
      property bool isError: false
      property var value: ({})
      property var error: ({
                             message: "controlled read denial"
                           })
      signal finished
    }
  }
  Component {
    id: interfaceFactory
    NmDevice.Interface {
      owner: "org.freedesktop.NetworkManager"
      path: "/fixture/focused/read"
      iface: "org.freedesktop.NetworkManager.IP6Config"
      fields: ["Nameservers"]
      autoSeed: false
    }
  }
  function retrySnapshot(retry) {
    return {
      pending: retry.pending,
      interval: retry.interval,
      nextDelay: retry.nextDelay
    };
  }
  function retryControls() {
    retryEvents = [];
    var retry = retryFactory.createObject(root), result = {};
    retry.schedule();
    result.first = retrySnapshot(retry);
    retry.schedule();
    result.coalesced = retrySnapshot(retry);
    retry.cancelPending();
    result.cancelled = retrySnapshot(retry);
    retry.schedule();
    result.second = retrySnapshot(retry);
    retry.resetBackoff();
    result.backoffOnly = retrySnapshot(retry);
    retry.dispatch(); // Controlled expiry, not a native Timer timing proof.
    retry.schedule();
    result.afterPreservedEvent = retrySnapshot(retry);
    retry.reset();
    result.reset = retrySnapshot(retry);
    result.delays = [];
    for (var i = 0; i < 10; i++) {
      retry.schedule();
      result.delays.push(retry.interval);
      retry.dispatch();
    }
    retry.schedule();
    retry.live = false;
    result.retired = retrySnapshot(retry);
    retry.dispatch();
    retry.schedule();
    result.retiredAfterAttempts = retrySnapshot(retry);
    result.events = retryEvents.slice();
    retry.destroy();
    return result;
  }
  function overlapControl() {
    var record = interfaceFactory.createObject(root), replies = [];
    record._testReads = {
      bulk: function (request) {
        var reply = replyFactory.createObject(root, {
                                                value: {
                                                  Nameservers: [[1]]
                                                }
                                              });
        replies.push(reply);
        return reply;
      },
      property: function (name) {
        var reply = replyFactory.createObject(root, {
                                                isError: true
                                              });
        replies.push(reply);
        return reply;
      }
    };
    record.reconcile();
    record.invalidate("Nameservers");
    replies[1].finished();
    var result = {
      afterFailure: retrySnapshot(record.readRetry),
      absent: record.facts.Nameservers === undefined
    };
    record.readRetry.dispatch();
    result.expiredDuringBulk = {
      pending: record.readRetry.pending,
      reading: record.reading,
      dirtyAgain: record.dirtyAgain,
      replies: replies.length
    };
    replies[0].finished();
    result.afterOldBulk = {
      absent: record.facts.Nameservers === undefined,
      reading: record.reading,
      dirtyAgain: record.dirtyAgain,
      replies: replies.length,
      nextDelay: record.readRetry.nextDelay
    };
    replies[2].value = {
      Nameservers: [[2]]
    };
    replies[2].finished();
    result.recovered = {
      facts: record.facts,
      reading: record.reading,
      pending: record.readRetry.pending
    };
    record.retire();
    record.destroy();
    for (var reply of replies)
      reply.destroy();
    return result;
  }
  function beginDeferredRefreshControl() {
    // Capture only dispatch scheduling. Use the actual session factory,
    // retirement, queue and refresh-admission functions, not a model of them.
    refreshControl = {
      result: {}
    };
    NmState._testDeferredRefresh = [];
    NmState.reconcileProfiles();
    NmState.reconcileProfiles();
    return NmState.refreshPending && NmState._hasActiveProfileReads();
  }
  function replaceDeferredRefreshOwner() {
    var owner = NmState._owner, result = refreshControl.result;
    var oldRequest = NmState._queuedProfileRefresh;
    NmState._queueProfileRefresh();
    result.coalesced = NmState._testDeferredRefresh.length === 1;
    refreshControl.oldCallback = NmState._testDeferredRefresh[0];
    NmState._changeOwner("");
    result.revoked = NmState._queuedProfileRefresh === null && !oldRequest.session.live;
    NmState._changeOwner(owner);
    NmState.reconcileProfiles();
    return NmState.refreshPending && NmState._hasActiveProfileReads();
  }
  function deferredRefreshControl() {
    var result = refreshControl.result;
    var newRequest = NmState._queuedProfileRefresh;
    var newCallback = NmState._testDeferredRefresh[1];
    refreshControl.oldCallback();
    result.oldPreservesNew = NmState._queuedProfileRefresh === newRequest;
    result.oldDoesNotRequestSweep = !NmState.refreshPending;
    newCallback();
    result.activeReadQuery = NmState._hasActiveProfileReads();
    result.newAdmitted = NmState._queuedProfileRefresh === null && NmState._hasActiveProfileReads();
    NmState._queueProfileRefresh();
    var consumedCallback = NmState._testDeferredRefresh[2];
    NmState.reconcileProfiles();
    result.explicitConsumesQueue = NmState._queuedProfileRefresh === null;
    consumedCallback();
    result.explicitStillPending = NmState.refreshPending;
    NmState._testDeferredRefresh = null;
    refreshControl = ({});
    return result;
  }
  function dnsControls() {
    var zero = Array(16).fill(0), loopback = zero.slice();
    loopback[15] = 1;
    var malformed = [undefined, null, "0000000000000000", [], new ArrayBuffer(0), Array(15).fill(0), Array(17).fill(0), Array(16).fill("0"), Array(16).fill(-1), Array(16).fill(256), Array(16).fill(0.5), Array(16).fill(NaN), Array(16).fill(Infinity), new DataView(new ArrayBuffer(16)),
                     {
                       length: 16
                     },
                     Array(16), Array(16).fill(false), new Float64Array(Array(16).fill(0.5)), new Int16Array(Array(16).fill(-1)), new Uint16Array(Array(16).fill(256))];
    var groups = [[0, 0, 0, 0, 0, 0, 0, 0], [0, 0, 0, 0, 0, 0, 0, 1], [0, 0, 1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6, 0, 0], [1, 0, 0, 2, 0, 0, 3, 4], [1, 0, 2, 3, 4, 5, 6, 7], [0x2001, 0xdb8, 1, 2, 3, 4, 5, 6], [0, 0, 0, 0, 0, 0xffff, 0xc000, 0x201], [1, 0, 0, 2, 0, 0, 0, 3]];
    var bytes = groups.map(g => g.reduce((out, word) => out.concat([word >> 8, word & 255]), []));
    var offsetBuffer = new Uint8Array(20);
    offsetBuffer.set(loopback, 2);
    var typed = [loopback, new Uint8Array(loopback), new Uint8Array(loopback).buffer, new Uint8Array(offsetBuffer.buffer, 2, 16), new Int16Array(loopback), new Float64Array(loopback)];
    return {
      admitted: typed.map(value => IpAddress.octets(value)),
      rejected: malformed.map(value => IpAddress.octets(value)),
      invalidText: malformed.map(value => IpAddress.ipv6(value)),
      formatted: groups.map(g => IpAddress.formatGroups(g)),
      decoded: bytes.map(value => IpAddress.ipv6(value)),
      typed: typed.map(value => IpAddress.ipv6(value)),
      siblings: IpAddress.nameservers(true, [loopback, null, zero, Array(16).fill(256), loopback]),
      ipv4: IpAddress.nameservers(false, [
                                    {
                                      address: "198.18.0.53"
                                    },
                                    null,
                                    {},
                                    {
                                      address: "198.18.0.54"
                                    },
                                    {
                                      address: "198.18.0.53"
                                    }
                                  ]),
      empty: [undefined, null,
        {},
        "bad", []].map(value => IpAddress.nameservers(true, value))
    };
  }
  function result(value) {
    operations = operations.concat([value]);
  }
  IpcHandler {
    target: "nmBackend"
    function state(): string {
      return JSON.stringify({
                              available: NmState.available,
                              epoch: NmState.epoch,
                              manager: NmState.manager,
                              profiles: NmState.profiles,
                              active: NmState.activeConnections,
                              devices: NmState.devices,
                              aps: NmState.accessPoints,
                              ips: NmState.ipConfigs,
                              counts: NmState.recordCounts,
                              refreshing: NmState.refreshing,
                              error: NmState.errorText,
                              operations: root.operations,
                              reads: root.readDiagnostics(),
                              fence: root.fenceCompleted,
                              ipSettlements: root.ipSettlements,
                              vpn: VPNService.connections,
                              vpnConnecting: VPNService.connecting,
                              vpnError: VPNService.lastError,
                              network: {
                                networks: NetworkService.networks,
                                profiles: NetworkService.existingProfiles,
                                wifi: NetworkService.activeWifiDetails,
                                ethernet: NetworkService.activeEthernetDetails,
                                wifiConnected: NetworkService.wifiConnected,
                                scanning: NetworkService.scanningActive,
                                connecting: NetworkService.connecting,
                                error: NetworkService.lastError
                              },
                              diagnostics: {
                                activeWifiIf: NetworkService.activeWifiIf,
                                wifiPath: NetworkService._activeWifiDevicePath(),
                                sessionCreated: NmState._session !== null,
                                owner: NmState._owner,
                                profilesReading: NmState._profilesReading,
                                deferredRefreshCallbacks: NmState._testDeferredRefresh === null ? 0 : NmState._testDeferredRefresh.length,
                                refs: Object.values(NmState._devices).map(d => ({
                                  refs: d.references,
                                  type: typeof d.references.ip4,
                                  text: String(d.references.ip4)
                                }))
    }
  });
}
function activate(path: string): string {
  return NmState.activate(path, "/", "/", root.result);
}
function deactivate(uuid: string): string {
  return NmState.deactivate(uuid, root.result);
}
function forget(path: string): string {
  return NmState.deleteProfile(path, root.result);
}
function scan(path: string): string {
  return NmState.requestScan(path, root.result);
}
function reconcile() {
  NmState.reconcileProfiles();
}
function fence(): int {
  var ticket = ++root.fenceRequested;
  Qt.callLater(function () {
    Qt.callLater(function () {
      root.fenceCompleted = ticket;
    });
  });
  return ticket;
}
function observeIp(key: string) {
  root.observeIp(key);
}
function ssidShapes(path: string): string {
  var profile = NmState._profiles[path];
  return JSON.stringify([undefined, null, [], new ArrayBuffer(0), [65, 195, 169], new Uint8Array([65, 195, 169]).buffer, [255, 128, 65]].map(bytes => profile.decodeSsid(bytes)));
}
function readControls(): string {
  return JSON.stringify({
                          retry: root.retryControls(),
                          overlap: root.overlapControl(),
                          dns: root.dnsControls()
                        });
}
function deferredRefreshControl(): string {
  return JSON.stringify(root.deferredRefreshControl());
}
function beginDeferredRefreshControl(): bool {
  return root.beginDeferredRefreshControl();
}
function replaceDeferredRefreshOwner(): bool {
  return root.replaceDeferredRefreshOwner();
}
function reconcileDevice(path: string) {
  NmState.reconcileDevice(path);
}
function reconcileManager() {
  NmState._session.manager.reconcile();
}
function retireManager(): bool {
  const manager = NmState._session.manager;
  if (!manager.live || !manager.readRetry.pending)
    return false;
  manager.retire();
  return !manager.live && !manager.readRetry.pending;
}
function vpnConnect(uuid: string) {
  VPNService.connect(uuid);
}
function vpnDisconnect(uuid: string) {
  VPNService.disconnect(uuid);
}
function wifiConnect(text: string) {
  var a = JSON.parse(text);
  if (a.legacy)
    NetworkService.connect(a.ssid, "synthetic-only", a.hidden, a.identity, a.enterprise);
  else
    NetworkService.connect(a.ssid, "synthetic-only", a.hidden, "wpa2-eap", a.identity, a.enterprise);
}
function activateWifi(text: string): string {
  var a = JSON.parse(text);
  var id = NmState.activateWifi(a.ssid, "synthetic-only", true, "wpa2-eap", a.identity, a.enterprise, a.device, "/", root.result);
  return JSON.stringify({
                          id: id,
                          pendingAtReturn: !root.operations.some(o => o.id === id)
                        });
}
function stop() {
  Qt.quit();
}
}
}
