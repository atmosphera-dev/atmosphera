#!/usr/bin/env python3
"""Production NM records against a private controlled protocol service."""
import argparse
import json
import re
import shutil
from pathlib import Path

from nm_test_support import GuestRun, PrivateBus, SOURCE, run, wait_for
from qml_probe import bootstrap_fixture

NM = "org.freedesktop.NetworkManager"
ROOT = "/org/freedesktop/NetworkManager"
PROFILE = ROOT + "/Settings/1"


RETRY_PROBE = """import QtQuick
import Quickshell
import Quickshell.Io
import qs.Services.Networking

ShellRoot {
  IpcHandler {
    target: "nmRetry"
    function state(): string {
      return JSON.stringify({
        available: NmState.available,
        epoch: NmState.epoch,
        error: NmState.errorText,
        refreshing: NmState.refreshing,
        profileError: NmState._profiles["/org/freedesktop/NetworkManager/Settings/1"]?.errorText || "",
        connection: VPNService.connections["fixture-uuid"]?.name || ""
      });
    }
    function stop() { Qt.quit(); }
  }
}
"""


def retry_probe(owner, case):
    """Use only production owners and a native reply, including on the parent."""
    bus = PrivateBus(owner)
    list_read = case == "list-retry"
    path, method = (ROOT + "/Settings", "ListConnections") if list_read else (PROFILE, "GetSettings")
    bus.control("deny", path=path, method=method)
    shell = owner.work / "shell"
    shutil.copytree(SOURCE, shell, ignore=shutil.ignore_patterns(".git", ".envrc"))
    (shell / "shell.qml").write_text(bootstrap_fixture(RETRY_PROBE))
    child = owner.launch(["qs", "-p", shell, "--no-color"], "retry-shell", bus.env)

    def ipc(member):
        return run(["qs", "-p", shell, "ipc", "call", "nmRetry", member], env=bus.env, check=False)

    def observed():
        result = ipc("state")
        if result.returncode or not result.stdout.lstrip().startswith("{"):
            assert child.poll() is None, "retry shell exited; read retry-shell.log"
            return {}
        return json.loads(result.stdout)

    def denied(snapshot):
        field = "error" if list_read else "profileError"
        return snapshot.get("available") and "Permission denied" in snapshot.get(field, "") \
            and not snapshot["refreshing"] and not snapshot["connection"]

    before = wait_for(lambda: value if denied(value := observed()) else None, "initial read denial")
    calls = bus.control("calls")
    assert any(call["method"] == method and call["path"] == path for call in calls)
    bus.control("allow", path=path, method=method)

    def recovered():
        value = observed()
        return value if value.get("connection") == "Initial" and not value["refreshing"] else None

    after = wait_for(recovered, f"{method} retry reaches VPN facade without a signal")
    wire = bus.control("calls")
    owner.check(case + "-recovers-within-owner", after["epoch"] == before["epoch"], state=after)
    owner.check(case + "-no-command-replay", not any(
        call["method"] in ("ActivateConnection", "AddAndActivateConnection", "Delete", "Set") for call in wire))
    if not list_read:
        owner.check(case + "-no-list-sweep", sum(call["method"] == "ListConnections" for call in wire) == 1)
    ipc("stop").check_returncode()
    owner.check(case + "-normal-exit", child.wait(timeout=10) == 0)


def replace_once(text, before, after):
    assert text.count(before) == 1, "focused control seam changed: " + before
    return text.replace(before, after, 1)


def install_read_controls(shell):
    """Stage fixture-local transport/scheduler seams; retain production logic."""
    device = shell / "Services/Networking/NmDevice.qml"
    text = replace_once(device.read_text(), "    id: record\n", """    id: record
    property var _testReads: null
    function _testAsyncCall(request) {
      return _testReads ? _testReads.bulk(request) : SystemBus.asyncCall(request);
    }
    function _testGetProperty(name) {
      return _testReads ? _testReads.property(name) : endpoint.getProperty(name);
    }
""")
    text = replace_once(text, "var reply = SystemBus.asyncCall({", "var reply = record._testAsyncCall({")
    text = replace_once(text, "var reply = endpoint.getProperty(name);", "var reply = record._testGetProperty(name);")
    device.write_text(text)
    ip = shell / "Services/Networking/NmIpConfig.qml"
    ip.write_text(replace_once(ip.read_text(), "  id: root\n",
                              "  id: root\n  property alias nmTestTransport: transport\n"))
    state = shell / "Services/Networking/NmState.qml"
    text = replace_once(state.read_text(), "  id: root\n", """  id: root
  property var _testDeferredRefresh: null
  function _testDeferProfileRefresh(callback) {
    if (_testDeferredRefresh !== null)
      _testDeferredRefresh.push(callback);
    else
      Qt.callLater(callback);
  }
""")
    text = replace_once(text, "Qt.callLater(function () {\n      root._dispatchProfileRefresh(request);",
                        "root._testDeferProfileRefresh(function () {\n      root._dispatchProfileRefresh(request);")
    state.write_text(text)


def check_read_controls(owner, controls):
    retry = controls["retry"]
    owner.check("focused-retry-first-and-coalesced", retry["first"] == retry["coalesced"]
                == dict(pending=True, interval=250, nextDelay=500), retry=retry)
    owner.check("focused-retry-cancel-retains-debt", retry["cancelled"] == dict(pending=False, interval=250, nextDelay=500)
                and retry["second"] == dict(pending=True, interval=500, nextDelay=1000))
    owner.check("focused-retry-reset-backoff-preserves-event", retry["backoffOnly"] == dict(pending=True, interval=500, nextDelay=250)
                and retry["afterPreservedEvent"] == dict(pending=True, interval=250, nextDelay=500))
    owner.check("focused-retry-full-reset-cancels", retry["reset"] == dict(pending=False, interval=250, nextDelay=250))
    owner.check("focused-retry-progression-and-cap", retry["delays"] == [250, 500, 1000, 2000, 4000, 8000, 16000, 30000, 30000, 30000])
    owner.check("focused-retry-pending-cleared-before-emission", retry["events"] == [dict(pending=False, nextDelay=n)
                for n in [250, 500, 1000, 2000, 4000, 8000, 16000, 30000, 30000, 30000, 30000]])
    owner.check("focused-retry-retirement-cancels-and-rejects", retry["retired"] == retry["retiredAfterAttempts"]
                == dict(pending=False, interval=30000, nextDelay=30000))
    overlap = controls["overlap"]
    owner.check("focused-overlap-failed-property-owns-debt", overlap["absent"]
                and overlap["afterFailure"] == dict(pending=True, interval=250, nextDelay=500), overlap=overlap)
    owner.check("focused-overlap-expiry-coalesces-into-bulk", overlap["expiredDuringBulk"]
                == dict(pending=False, reading=True, dirtyAgain=True, replies=2))
    owner.check("focused-overlap-old-bulk-skips-invalidated-value", overlap["afterOldBulk"]
                == dict(absent=True, reading=True, dirtyAgain=False, replies=3, nextDelay=250))
    owner.check("focused-overlap-one-followup-recovers", overlap["recovered"]
                == dict(facts={"Nameservers": [[2]]}, reading=False, pending=False))
    dns = controls["dns"]
    expected = ["::", "::1", "::1:2:3:4:5:6", "1:2:3:4:5:6::", "1::2:0:0:3:4",
                "1:0:2:3:4:5:6:7", "2001:db8:1:2:3:4:5:6", "::ffff:c000:201", "1:0:0:2::3"]
    owner.check("focused-dns-group-format-and-byte-order", dns["formatted"] == dns["decoded"] == expected, dns=dns)
    owner.check("focused-dns-admits-native-and-numeric-views", dns["admitted"] == [[0] * 15 + [1]] * 6
                and dns["typed"] == ["::1"] * 6)
    owner.check("focused-dns-rejects-malformed-without-coercion", dns["rejected"] == [None] * 20 and dns["invalidText"] == [""] * 20)
    owner.check("focused-dns-family-order-duplicates-and-invalid-siblings", dns["siblings"] == ["::1", "::", "::1"]
                and dns["ipv4"] == ["198.18.0.53", "198.18.0.54", "198.18.0.53"] and dns["empty"] == [[]] * 5)


def native_read_matrix(owner, bus, ipc, state, until, calls):
    """Real daemon replies and production owners; no synthetic retry dispatch."""
    settings_path = ROOT + "/Settings"
    vpn, wifi = ROOT + "/Settings/80", ROOT + "/Settings/81"
    device, ip6 = ROOT + "/Devices/80", ROOT + "/IP6Config/80"
    radio = ROOT + "/Devices/81"
    key = "6:" + ip6

    def put_profile(path, name, kind, uuid, ssid=None):
        settings = {"connection": {"uuid": uuid, "id": name, "type": kind}}
        if ssid is not None:
            settings["802-11-wireless"] = {"ssid": list(ssid.encode())}
        bus.control("put", path=path, iface=NM + ".Settings.Connection", settings=settings)

    def fence():
        ticket = int(ipc("fence").stdout)
        return until(lambda s: s["fence"] >= ticket, "two-turn backend event fence")

    def accepted_reads(method, path):
        return [call for call in calls(method, path) if call.get("reply") in ("held", "replied")]

    def held_reads(method, path, owner_name):
        return [call for call in calls(method, path)
                if call.get("reply") == "held" and call["owner"] == owner_name]

    def quiet(label):
        def settled(s):
            reads = s["reads"]
            return (not s["refreshing"] and not reads["refreshPending"] and not reads["queued"]
                    and reads["list"] is not None
                    and reads["manager"] is not None
                    and all(not r["pending"] and not r["reading"] and not r.get("dirtyAgain", False)
                            for r in [reads["list"], reads["manager"], *reads["profiles"].values(), *reads["ips"].values()]))
        until(settled, label + " has no retry or active read")
        before = {m: len(calls(m)) for m in ("ListConnections", "GetSettings", "GetAll", "ActivateConnection", "AddAndActivateConnection")}
        snapshot = fence()
        after = {m: len(calls(m)) for m in before}
        owner.check(label + "-pending-false-fenced-no-rescan", settled(snapshot) and before == after,
                    before=before, after=after, reads=snapshot["reads"])

    put_profile(vpn, "Recovered VPN", "wireguard", "recovery-vpn")
    put_profile(wifi, "Recovered saved Wi-Fi", "802-11-wireless", "recovery-wifi", "Recovered SSID")
    bus.control("put", path=ip6, iface=NM + ".IP6Config", introspect=False, props={
        "AddressData": ["aa{sv}", [{"address": "2001:db8::80", "prefix": 64}]], "Gateway": ["s", "2001:db8::1"],
        "Nameservers": ["aay", [[32, 1, 13, 184] + [0] * 11 + [83]]]})
    bus.control("put", path=device, iface=NM + ".Device", props={
        "Interface": ["s", "native-recovery"], "DeviceType": ["u", 1], "State": ["u", 100],
        "Ip4Config": ["o", "/"], "Ip6Config": ["o", ip6]})
    bus.control("put", path=device, iface=NM + ".Device.Wired", props={"Speed": ["u", 1000]})
    bus.control("put", path=radio, iface=NM + ".Device", props={
        "Interface": ["s", "recovery-wifi"], "DeviceType": ["u", 2], "State": ["u", 30],
        "Ip4Config": ["o", "/"], "Ip6Config": ["o", "/"]})
    bus.control("put", path=radio, iface=NM + ".Device.Wireless", props={
        "ActiveAccessPoint": ["o", "/"], "AccessPoints": ["ao", []], "LastScan": ["x", 100]})
    bus.control("change", path=ROOT, iface=NM, props={"Devices": [device, radio], "ActiveConnections": []})
    bus.control("deny", path=settings_path, method="ListConnections")
    bus.control("deny", path=vpn, method="GetSettings")
    bus.control("deny", path=wifi, method="GetSettings")
    old_epoch = state()["epoch"]
    bus.control("restart")
    denied = until(lambda s: s["epoch"] > old_epoch and s["reads"]["list"] is not None
                   and s["reads"]["list"]["pending"] and not s["refreshing"], "initial list denial owns backoff, not spinner")
    owner.check("native-list-initial-denial-no-summary", not denied["profiles"], reads=denied["reads"])
    bus.control("delay", path=settings_path, method="ListConnections")
    before = len(calls("ListConnections"))
    bus.control("allow", path=settings_path, method="ListConnections")
    wait_for(lambda: len(calls("ListConnections")) > before, "unsignalled list retry held")
    until(lambda s: s["refreshing"] and s["reads"]["list"]["reading"]
          and not s["reads"]["list"]["pending"], "list retry start publishes refreshing")
    bus.control("release")
    until(lambda s: all(s["reads"]["profiles"].get(p, {}).get("pending") for p in (vpn, wifi))
          and not s["refreshing"], "both summary failures own backoff")
    list_count = len(calls("ListConnections"))
    for path in (vpn, wifi):
        bus.control("delay", path=path, method="GetSettings")
        bus.control("allow", path=path, method="GetSettings")
    until(lambda s: all(s["reads"]["profiles"][p]["reading"] for p in (vpn, wifi)) and s["refreshing"],
          "held unsignalled profile retries publish active reads")
    bus.control("release")
    recovered = until(lambda s: "recovery-vpn" in s["vpn"] and s["network"]["profiles"].get("Recovered SSID"),
                      "unsignalled VPN and saved Wi-Fi recovery reaches facades")
    owner.check("native-summary-recovery-no-global-enumeration", len(calls("ListConnections")) == list_count,
                state=recovered)
    bus.control("configure", activation="success", activationReply="normal")
    before_new = len(calls("AddAndActivateConnection"))
    before_saved = len(calls("ActivateConnection"))
    until(lambda s: s["diagnostics"]["wifiPath"] == radio, "saved activation has a wireless device")
    ipc("wifiConnect", json.dumps(dict(ssid="Recovered SSID")))
    wait_for(lambda: len(calls("ActivateConnection")) == before_saved + 1, "saved Wi-Fi selects existing activation")
    selected = until(lambda s: any(a.get("Connection") == wifi for a in s["active"].values()), "selected saved profile is active")
    owner.check("native-recovered-wifi-uses-existing-profile", len(calls("AddAndActivateConnection")) == before_new,
                active=selected["active"])
    quiet("native-profile-recovery")

    # Updated consumes a waiting summary retry immediately; further updates
    # during that read coalesce into exactly one current-revision follow-up.
    bus.control("deny", path=wifi, method="GetSettings")
    bus.control("signal", path=wifi, iface=NM + ".Settings.Connection", member="Updated")
    until(lambda s: s["reads"]["profiles"][wifi]["pending"], "Wi-Fi retry debt before Updated")
    bus.control("delay", path=wifi, method="GetSettings")
    before = len(accepted_reads("GetSettings", wifi))
    live_owner = state()["diagnostics"]["owner"]
    held_before = len(held_reads("GetSettings", wifi, live_owner))
    bus.control("allow", path=wifi, method="GetSettings")
    bus.control("signal", path=wifi, iface=NM + ".Settings.Connection", member="Updated")
    until(lambda s: s["reads"]["profiles"][wifi]["reading"] and not s["reads"]["profiles"][wifi]["pending"],
          "Updated cancels waiting debt on read start")
    wait_for(lambda: len(held_reads("GetSettings", wifi, live_owner)) == held_before + 1,
             "daemon captured profile recovery")
    for name in ("Recovery burst one", "Recovery burst final"):
        bus.control("settings", path=wifi, settings={
            "connection": {"uuid": "recovery-wifi", "id": name, "type": "802-11-wireless"},
            "802-11-wireless": {"ssid": list(b"Recovered SSID")}})
    until(lambda s: s["reads"]["profiles"][wifi]["dirtyAgain"], "Updated burst coalesced behind held recovery")
    bus.control("release")
    until(lambda s: s["profiles"].get(wifi, {}).get("id") == "Recovery burst final", "current Updated revision wins")
    owner.check("native-retry-updated-burst-single-followup", len(accepted_reads("GetSettings", wifi)) == before + 2)
    quiet("native-updated-satisfies-debt")

    # Failure of a later enumeration retains already published summaries.
    bus.control("deny", path=settings_path, method="ListConnections")
    ipc("reconcile")
    retained = until(lambda s: s["reads"]["list"]["pending"] and not s["refreshing"], "later list failure settles")
    owner.check("native-list-failure-retains-inventory", vpn in retained["profiles"] and wifi in retained["profiles"])
    bus.control("allow", path=settings_path, method="ListConnections")
    quiet("native-list-recovery")
    bus.control("deny", path=settings_path, method="ListConnections")
    ipc("reconcile")
    until(lambda s: s["reads"]["list"]["pending"] and not s["refreshing"], "list debt before explicit refresh")
    bus.control("allow", path=settings_path, method="ListConnections")
    ipc("reconcile")
    quiet("native-explicit-refresh-satisfies-debt")

    # The daemon captures GetAll values before holding its reply. Observe the
    # actual seeded signal synchronously, before any follow-up can hide absence.
    until(lambda s: s["network"]["ethernet"].get("dns6") == ["2001:db8::53"], "native IPv6 linked DNS")
    ipc("observeIp", key)
    bus.control("delay", path=ip6, method="GetAll")
    before = len(calls("GetAll", ip6))
    ipc("reconcileDevice", device)
    wait_for(lambda: len(calls("GetAll", ip6)) == before + 1, "linked IP bulk held")
    bus.control("deny", path=ip6, method="Get")
    bus.control("change", path=ip6, iface=NM + ".IP6Config", invalidated=["Nameservers"])
    until(lambda s: s["reads"]["ips"][key]["reading"]
          and (s["reads"]["ips"][key]["pending"] or s["reads"]["ips"][key]["dirtyAgain"])
          and s["network"]["ethernet"].get("dns6") == [],
          "failed property Get owns debt while older GetAll is held")
    bus.control("allow", path=ip6, method="Get")
    bus.control("release")
    overlap = until(lambda s: s["ipSettlements"] and s["network"]["ethernet"].get("dns6") == ["2001:db8::53"],
                    "follow-up bulk heals actual DNS without another service signal")
    first = overlap["ipSettlements"][0]
    owner.check("native-overlap-old-bulk-skips-invalidated-dns-and-keeps-debt",
                "Nameservers" not in first["facts"] and (first["read"]["pending"] or first["read"]["dirtyAgain"]),
                settlements=overlap["ipSettlements"])
    owner.check("native-overlap-followup-read", len(calls("GetAll", ip6)) >= before + 2)
    quiet("native-ip-overlap")

    # Current record retirement cancels queued debt. Reuse the exact path
    # before releasing a previously captured successful reply.
    bus.control("deny", path=wifi, method="GetSettings")
    bus.control("signal", path=wifi, iface=NM + ".Settings.Connection", member="Updated")
    until(lambda s: s["reads"]["profiles"][wifi]["pending"], "summary debt before removal")
    bus.control("remove", path=wifi)
    until(lambda s: wifi not in s["reads"]["profiles"], "failed record retired")
    retired_calls = len(calls("GetSettings", wifi))
    fence()
    owner.check("native-removed-summary-debt-no-dispatch", len(calls("GetSettings", wifi)) == retired_calls)
    bus.control("allow", path=wifi, method="GetSettings")
    bus.control("delay", path=vpn, method="GetSettings")
    live_owner = state()["diagnostics"]["owner"]
    held_before = len(held_reads("GetSettings", vpn, live_owner))
    bus.control("settings", path=vpn, settings={"connection": {"uuid": "old-held", "id": "Old held", "type": "vpn"}})
    until(lambda s: s["reads"]["profiles"][vpn]["reading"], "successful old summary held")
    wait_for(lambda: len(held_reads("GetSettings", vpn, live_owner)) == held_before + 1,
             "daemon captured old summary")
    bus.control("remove", path=vpn)
    until(lambda s: vpn not in s["reads"]["profiles"], "old held record removed")
    put_profile(vpn, "Reused current", "wireguard", "reused-current")
    bus.control("signal", path=settings_path, iface=NM + ".Settings", member="NewConnection", signature="(o)", args=[vpn])
    until(lambda s: s["reads"]["profiles"].get(vpn, {}).get("reading"), "replacement path has its own held read")
    wait_for(lambda: len(held_reads("GetSettings", vpn, live_owner)) == held_before + 2,
             "daemon captured replacement summary")
    bus.control("release")
    reused = until(lambda s: s["profiles"].get(vpn, {}).get("uuid") == "reused-current", "replacement survives old successful reply")
    owner.check("native-reused-path-no-old-resurrection", "old-held" not in reused["vpn"])
    quiet("native-reused-path")

    # Actual owner replacement closes the old connection; it does NOT deliver
    # an old successful reply. Both list and profile debt die with that owner.
    for path, method in ((settings_path, "ListConnections"), (vpn, "GetSettings")):
        bus.control("deny", path=path, method=method)
    ipc("reconcile")
    until(lambda s: s["reads"]["list"]["pending"] and s["reads"]["profiles"][vpn]["pending"], "owner has both retry debts")
    old_epoch = state()["epoch"]
    bus.control("lose")
    lost = until(lambda s: not s["available"] and s["reads"]["list"] is None, "native owner retires debts")
    owner.check("native-owner-loss-clears-retry-owners", not lost["reads"]["profiles"] and not lost["reads"]["ips"])
    for path, method in ((settings_path, "ListConnections"), (vpn, "GetSettings")):
        bus.control("allow", path=path, method=method)
    enumerations = len(calls("ListConnections"))
    mutations = len(calls("ActivateConnection"))
    bus.control("appear")
    until(lambda s: s["epoch"] > old_epoch and s["profiles"].get(vpn, {}).get("uuid") == "reused-current", "successor reseeds reused path")
    quiet("native-successor")
    owner.check("native-successor-one-seed-no-command-replay", len(calls("ListConnections")) == enumerations + 1
                and len(calls("ActivateConnection")) == mutations)
    live_owner = state()["diagnostics"]["owner"]
    controlled_reads = ((settings_path, "ListConnections"), (vpn, "GetSettings"))
    held_before = {method: len(held_reads(method, path, live_owner)) for path, method in controlled_reads}
    for path, method in controlled_reads:
        bus.control("delay", path=path, method=method)
    ipc("reconcile")
    until(lambda s: s["reads"]["list"]["reading"] and s["reads"]["profiles"][vpn]["reading"], "old owner holds both native reads")
    wait_for(lambda: all(len(held_reads(method, path, live_owner)) == held_before[method] + 1
                         for path, method in controlled_reads), "daemon captured both old owner reads")
    old_epoch = state()["epoch"]
    bus.control("settings", path=vpn, settings={"connection": {
        "uuid": "successor-held", "id": "Successor held", "type": "wireguard"}})
    enumerations = len(calls("ListConnections"))
    successor_owner = bus.control("restart")
    until(lambda s: s["epoch"] > old_epoch and s["reads"]["list"] is not None
          and s["reads"]["list"]["reading"] and not s["profiles"], "new owner holds fresh enumeration")
    wait_for(lambda: len(held_reads("ListConnections", settings_path, successor_owner)) == 1,
             "daemon captured successor enumeration")
    bus.control("release")
    successor = until(lambda s: s["profiles"].get(vpn, {}).get("uuid") == "successor-held", "new owner reads successor summary")
    owner.check("native-held-owner-replacement-reseeds-not-old-reply", "reused-current" not in successor["vpn"]
                and len(calls("ListConnections")) == enumerations + 1, state=successor)
    quiet("native-held-owner-replacement")
    bus.control("deny", path=ip6, method="Get")
    bus.control("deny", path=ip6, method="GetAll")
    bus.control("change", path=ip6, iface=NM + ".IP6Config", invalidated=["Nameservers"])
    until(lambda s: s["reads"]["ips"][key]["pending"], "linked IP owns debt before last-reference retirement")
    bus.control("change", path=device, iface=NM + ".Device", props={"Ip6Config": "/"})
    until(lambda s: key not in s["reads"]["ips"], "last-reference retirement removes IP retry owner")
    retired_ip_calls = len(calls("GetAll", ip6))
    fence()
    owner.check("native-ip-retirement-no-retry-dispatch", len(calls("GetAll", ip6)) == retired_ip_calls)
    bus.control("allow", path=ip6, method="Get")
    bus.control("allow", path=ip6, method="GetAll")
    bus.control("remove", path=vpn)
    bus.control("change", path=ROOT, iface=NM, props={"Devices": [], "ActiveConnections": []})
    until(lambda s: not s["profiles"] and not s["devices"] and not s["ips"], "matrix records retired")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guest-profile", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--case", choices=("full", "list-retry", "profile-retry"), default="full")
    args = parser.parse_args()
    owner = GuestRun(args.guest_profile, args.work)
    try:
        if args.case != "full":
            retry_probe(owner, args.case)
            return
        bus = PrivateBus(owner)
        recovered_device = ROOT + "/Devices/90"
        bus.control("put", path=recovered_device, iface=NM + ".Device",
                    props={"Interface": ["s", "recovered-ethernet"], "DeviceType": ["u", 1], "State": ["u", 100]})
        bus.control("put", path=recovered_device, iface=NM + ".Device.Wired", props={"Speed": ["u", 1000]})
        bus.control("change", path=ROOT, iface=NM, props={"Devices": [recovered_device]})
        bus.control("deny", path=ROOT, method="GetAll")
        second_profile = ROOT + "/Settings/2"
        removed_profile = ROOT + "/Settings/3"
        bus.control("put", path=removed_profile, iface=NM + ".Settings.Connection", settings={"connection": {"uuid": "removed-before-seed", "id": "Removed", "type": "vpn"}})
        bus.control("delay", path=ROOT + "/Settings", method="ListConnections")
        shell = owner.work / "shell"
        shutil.copytree(SOURCE, shell, ignore=shutil.ignore_patterns(".git", ".envrc"))
        install_read_controls(shell)
        fixture = (SOURCE / "Scripts/dev/fixtures/nm-backend.qml").read_text()
        fixture = replace_once(fixture, "../../../Services/Networking/NmIpAddress.js",
                               "Services/Networking/NmIpAddress.js")
        (shell / "shell.qml").write_text(bootstrap_fixture(fixture))
        child = owner.launch(["qs", "-p", shell], "backend-shell", bus.env)
        def ipc(method, *values):
            return run(["qs", "-p", shell, "ipc", "call", "nmBackend", method, *values], env=bus.env)
        def state():
            result = run(["qs", "-p", shell, "ipc", "call", "nmBackend", "state"], env=bus.env, check=False)
            (owner.work / "latest-ipc.json").write_text(json.dumps(dict(rc=result.returncode, stdout=result.stdout, stderr=result.stderr)))
            if result.stdout.strip().startswith("{"):
                return json.loads(result.stdout)
            assert child.poll() is None, "backend shell exited; read backend-shell.log"
            return {}
        def until(predicate, description):
            return wait_for(lambda: (s if predicate(s := state()) else None), description, seconds=60)
        def profile(name, kind="wireguard", ssid=None):
            settings = {"connection": {"uuid": "fixture-uuid", "id": name, "type": kind}}
            if ssid:
                settings["802-11-wireless"] = {"ssid": list(ssid.encode())}
            return settings
        def calls(member, path=None):
            return [c for c in bus.control("calls") if c["method"] == member and (path is None or c["path"] == path)]
        until(lambda s: s.get("available"), "backend attaches to owner")
        # Synchronous controlled scheduling of actual functions, independent
        # of the native private-bus cases below (and never labeled as those).
        check_read_controls(owner, json.loads(ipc("readControls").stdout))
        wait_for(lambda: calls("ListConnections"), "held initial enumeration", seconds=60)
        bus.control("put", path=second_profile, iface=NM + ".Settings.Connection", settings={"connection": {"uuid": "added-during-seed", "id": "Added", "type": "vpn"}})
        bus.control("signal", path=ROOT + "/Settings", iface=NM + ".Settings", member="NewConnection", signature="(o)", args=[second_profile])
        bus.control("remove", path=removed_profile)
        bus.control("release")
        initial = until(lambda s: s.get("profiles", {}).get(PROFILE, {}).get("id") == "Initial", "initial profile seed")
        owner.check("owner-and-one-initial-enumeration", initial["available"] and len(calls("ListConnections")) == 1, state=initial)
        owner.check("initial-profile-reaches-vpn-facade", initial["vpn"]["fixture-uuid"]["name"] == "Initial")
        until(lambda s: bool(s.get("error")), "manager seed error is forwarded")
        wait_for(lambda: len(calls("GetAll", ROOT)) >= 3, "failed interface retries use backoff")
        bus.control("allow", path=ROOT, method="GetAll")
        recovered = until(lambda s: s.get("network", {}).get("ethernet", {}).get("ifname") == "recovered-ethernet",
                          "manager seed retries without an owner change or property signal")
        owner.check("manager-seed-failure-recovers-device-consumer", recovered["network"]["ethernet"]["ifname"] == "recovered-ethernet"
                    and len(calls("GetAll", ROOT)) >= 2, state=recovered)
        owner.check("successful-interface-recovery-stops-retries",
                    not recovered["reads"]["manager"]["pending"] and recovered["reads"]["manager"]["nextDelay"] == 250)
        bus.control("change", path=ROOT, iface=NM, props={"Devices": []})
        until(lambda s: not s["devices"], "remove recovered seed fixture")
        until(lambda s: second_profile in s["profiles"], "add survives seed reply")
        owner.check("subscribe-before-seed-membership-tombstones", removed_profile not in state()["profiles"] and not calls("GetSettings", removed_profile))
        bus.control("signal", path=ROOT + "/Settings", iface=NM + ".Settings", member="NewConnection", signature="(o)", args=[second_profile])
        owner.check("duplicate-add-keeps-one-profile-record", len(calls("GetSettings", second_profile)) == 1)
        deletion = ipc("forget", second_profile).stdout.strip()
        until(lambda s: any(o["id"] == deletion and o["status"] == "completed" for o in s["operations"]), "Delete removal before reply")
        owner.check("delete-removal-before-reply-settles-once", len([o for o in state()["operations"] if o["id"] == deletion and o["status"] != "accepted"]) == 1)
        bus.control("settings", path=PROFILE, settings=profile("Edited"))
        until(lambda s: s["profiles"].get(PROFILE, {}).get("id") == "Edited", "profile Updated")
        owner.check("targeted-profile-update", len(calls("ListConnections")) == 1)
        bus.control("settings", path=PROFILE, settings=profile("Wi-Fi", "802-11-wireless", "Fixture"))
        until(lambda s: s["profiles"].get(PROFILE, {}).get("ssid") == "Fixture", "all-profile type/SSID update")
        until(lambda s: "fixture-uuid" not in s["vpn"] and s["network"]["profiles"].get("Fixture"), "type edit reaches both facades")
        bus.control("settings", path=PROFILE, settings=profile("VPN again"))
        until(lambda s: s["profiles"].get(PROFILE, {}).get("type") == "wireguard", "non-VPN back to VPN")
        owner.check("all-profile-edits-and-type-changes", True)
        bus.control("delay", path=PROFILE, method="GetSettings")
        before = len(calls("GetSettings", PROFILE))
        bus.control("settings", path=PROFILE, settings=profile("Stale in-flight"))
        wait_for(lambda: len(calls("GetSettings", PROFILE)) > before, "held GetSettings")
        for name in ("Burst 1", "Burst 2", "Burst final"):
            bus.control("settings", path=PROFILE, settings=profile(name))
        bus.control("release")
        until(lambda s: s["profiles"].get(PROFILE, {}).get("id") == "Burst final", "final Updated survives coalescing")
        owner.check("updated-burst-final-edit", len(calls("GetSettings", PROFILE)) == before + 2)
        bus.control("configure", activation="success", activationReply="hold")
        operation = ipc("activate", PROFILE).stdout.strip()
        until(lambda s: any(a.get("State") == 2 for a in s.get("active", {}).values()), "signal before acceptance")
        owner.check("no-terminal-success-before-acceptance", not any(o["id"] == operation and o["status"] == "completed" for o in state()["operations"]))
        bus.control("release")
        until(lambda s: any(o["id"] == operation and o["status"] == "completed" for o in s["operations"]), "accepted observed activation")
        owner.check("activation-signal-reply-reversal", True)
        second = ipc("activate", PROFILE).stdout.strip()
        until(lambda s: len(s["active"]) == 2, "duplicate active UUID paths")
        bus.control("release")
        until(lambda s: any(o["id"] == second and o["status"] == "completed" for o in s["operations"]), "second active completion")
        owner.check("duplicate-active-uuid-not-collapsed", len(state()["active"]) == 2)
        operation = ipc("deactivate", "fixture-uuid").stdout.strip()
        until(lambda s: any(o["id"] == operation and o["status"] == "completed" for o in s["operations"]), "all active paths deactivated")
        owner.check("deactivation-observed-all-instances", not state()["active"])
        bus.control("configure", activation="failure", activationReply="normal")
        operation = ipc("activate", PROFILE).stdout.strip()
        until(lambda s: any(o["id"] == operation and o["status"] == "error" for o in s["operations"]), "accepted then failed")
        terminal = [o for o in state()["operations"] if o["id"] == operation and o["status"] != "accepted"]
        owner.check("accepted-then-failed-once", len(terminal) == 1 and not terminal[0]["ok"], results=terminal)
        bus.control("configure", activation="pending", activationReply="normal")
        ipc("vpnConnect", "fixture-uuid")
        pending = until(lambda s: s["vpnConnecting"] and any(a.get("State") == 1 for a in s["active"].values()), "facade remains busy after accepted request")
        failed_path = next(path for path, a in pending["active"].items() if a.get("State") == 1)
        owner.check("request-acceptance-is-not-connected", not pending["vpn"]["fixture-uuid"]["active"])
        bus.control("signal", path=failed_path, iface=NM + ".Connection.Active", member="StateChanged", signature="(uu)", args=[4, 7])
        until(lambda s: not s["vpnConnecting"] and bool(s["vpnError"]), "terminal StateChanged clears facade busy")
        owner.check("facade-accepted-then-failed-statechanged", not state()["vpn"]["fixture-uuid"]["active"])
        # One shared AP/IP graph, driven through real dbusqml Properties and
        # Wireless signals. These are controlled radio facts, not hardware proof.
        device, other = ROOT + "/Devices/10", ROOT + "/Devices/11"
        ap, spare, ip4 = ROOT + "/AccessPoint/1", ROOT + "/AccessPoint/2", ROOT + "/IP4Config/1"
        for path, ssid in ((ap, "Fixture"), (spare, "Other")):
            bus.control("put", path=path, iface=NM + ".AccessPoint", introspect=False,
                        props={"Ssid": ["ay", list(ssid.encode())], "Strength": ["y", 50], "Frequency": ["u", 5180], "Bandwidth": ["u", 80],
                               "Flags": ["u", 1], "WpaFlags": ["u", 0], "RsnFlags": ["u", 0x100]})
        bus.control("put", path=ip4, iface=NM + ".IP4Config", introspect=False,
                    props={"AddressData": ["aa{sv}", [{"address": "198.18.0.4", "prefix": 24}]], "Gateway": ["s", "198.18.0.1"],
                           "NameserverData": ["aa{sv}", [{"address": "198.18.0.53"}]]})
        for path in (device, other):
            bus.control("put", path=path, iface=NM + ".Device", props={"Interface": ["s", "fixture" + path.rsplit("/", 1)[1]], "DeviceType": ["u", 2],
                        "State": ["u", 100], "HwAddress": ["s", "02:00:00:00:00:01"], "ActiveConnection": ["o", "/"], "Ip4Config": ["o", ip4], "Ip6Config": ["o", "/"]})
            bus.control("put", path=path, iface=NM + ".Device.Wireless", props={"Bitrate": ["u", 54000], "ActiveAccessPoint": ["o", ap],
                        "AccessPoints": ["ao", [ap, spare]], "LastScan": ["x", 100]})
        bus.control("change", path=ROOT, iface=NM, props={"Devices": [device, other], "ActiveConnections": []})
        until(lambda s: all(s["devices"].get(path, {}).get("ipv4") == "198.18.0.4"
                            and s["devices"][path]["wifiSignal"] == "50" for path in (device, other)), "both devices' linked AP/IP facts")
        owner.check("shared-records-no-duplicate-proxies", state()["counts"]["accessPoints"] == 2 and state()["counts"]["ipConfigs"] == 1
                    and len(calls("GetAll", ip4)) == 1 and len(calls("GetAll", ap)) == 1)
        bus.control("change", path=device, iface=NM + ".Device", props={"State": 30})
        until(lambda s: s["diagnostics"]["activeWifiIf"] == "fixture11", "select remaining connected Wi-Fi device")
        bus.control("change", path=device, iface=NM + ".Device", props={"State": 100})
        snapshot = until(lambda s: all(d["connected"] for d in s["devices"].values()), "both Wi-Fi devices connected again")
        owner.check("wifi-actions-and-details-share-selected-device", snapshot["diagnostics"]["wifiPath"] == other, state=snapshot)
        bus.control("change", path=other, iface=NM + ".Device", props={"State": 30})
        until(lambda s: s["diagnostics"]["activeWifiIf"] == "fixture10", "restore selected Wi-Fi device")
        bus.control("change", path=other, iface=NM + ".Device", props={"State": 100})
        bus.control("change", path=ap, iface=NM + ".AccessPoint", props={"Strength": 77, "Frequency": 5955})
        bus.control("change", path=ip4, iface=NM + ".IP4Config", props={"AddressData": [{"address": "198.18.0.5", "prefix": 24}], "Gateway": "198.18.0.2", "NameserverData": [{"address": "198.18.0.54"}]})
        until(lambda s: all(d["ipv4"] == "198.18.0.5" and d["wifiSignal"] == "77" and d["wifiBand"] == "6 GHz" and d["dns4"] == ["198.18.0.54"] for d in s["devices"].values()), "same-path AP/IP changes")
        owner.check("same-path-ap-ip-updates-reach-device-consumers", True)
        until(lambda s: s["network"]["wifi"].get("ipv4") == "198.18.0.5" and s["network"]["networks"].get("Fixture", {}).get("signal") == 77, "network facade same-path projection")
        owner.check("ap-ip-security-reach-network-facade", state()["network"]["networks"]["Fixture"]["security"] == "wpa2-psk")
        # NM's ay is a native QByteArray -> QML ArrayBuffer, including an empty
        # buffer for a hidden AP/profile. Empty native buffers are not the same
        # as []: Qt can reject constructing a Uint8Array view over them.
        for label, raw, expected in (("ascii", b"Fixture", "Fixture"),
                                     ("utf8", "Cafe\u00e9".encode(), "Cafe\u00e9"),
                                     ("non-utf8", b"\xff\x80A", "\ufffd\ufffdA"),
                                     ("hidden-empty", b"", "")):
            settings = profile("Saved " + label, "802-11-wireless")
            settings["802-11-wireless"] = {"ssid": list(raw)}
            bus.control("settings", path=PROFILE, settings=settings)
            bus.control("change", path=ap, iface=NM + ".AccessPoint", props={"Ssid": list(raw)})
            snapshot = until(lambda s: s["profiles"].get(PROFILE, {}).get("ssid") == expected
                             and s["aps"].get(ap, {}).get("ssid") == expected, label + " AP/profile SSID")
            owner.check("native-ssid-ap-and-profile-" + label,
                        snapshot["profiles"][PROFILE]["id"] == "Saved " + label, state=snapshot)
        before = len(calls("Get", ap))
        bus.control("change", path=ap, iface=NM + ".AccessPoint", invalidated=["Ssid"])
        wait_for(lambda: len(calls("Get", ap)) == before + 1, "empty ay invalidation read")
        until(lambda s: s["aps"].get(ap, {}).get("ssid") == "", "empty ay after invalidation")
        owner.check("native-empty-ssid-invalidation", True)
        # Also seed an empty AP (rather than only sending PropertiesChanged).
        bus.control("put", path=ROOT + "/AccessPoint/3", iface=NM + ".AccessPoint", introspect=False,
                    props={"Ssid": ["ay", []], "Strength": ["y", 0]})
        bus.control("signal", path=device, iface=NM + ".Device.Wireless", member="AccessPointAdded",
                    signature="(o)", args=[ROOT + "/AccessPoint/3"])
        until(lambda s: ROOT + "/AccessPoint/3" in s["aps"], "hidden AP initial GetAll")
        bus.control("signal", path=device, iface=NM + ".Device.Wireless", member="AccessPointRemoved",
                    signature="(o)", args=[ROOT + "/AccessPoint/3"])
        until(lambda s: ROOT + "/AccessPoint/3" not in s["aps"], "hidden AP retired")
        settings = profile("Empty before seed", "802-11-wireless")
        settings["802-11-wireless"] = {"ssid": []}
        bus.control("put", path=second_profile, iface=NM + ".Settings.Connection", settings=settings)
        bus.control("signal", path=ROOT + "/Settings", iface=NM + ".Settings", member="NewConnection", signature="(o)", args=[second_profile])
        until(lambda s: s["profiles"].get(second_profile, {}).get("ssid") == "", "hidden profile initial GetSettings")
        owner.check("native-empty-ssid-initial-seeds", True)
        shapes = json.loads(ipc("ssidShapes", PROFILE).stdout)
        owner.check("ssid-js-array-buffer-and-absent-shapes", shapes == ["", "", "", "", "A\u00e9", "A\u00e9", "\ufffd\ufffdA"], shapes=shapes)
        bus.control("remove", path=second_profile)
        for path in (device, other):
            bus.control("change", path=path, iface=NM + ".Device", props={"State": 30})
        until(lambda s: not any(d["connected"] for d in s["devices"].values()), "disconnected SSID key controls")
        for ssid in ("toString", "constructor", "__proto__"):
            bus.control("change", path=ap, iface=NM + ".AccessPoint", props={"Ssid": list(ssid.encode())})
            snapshot = until(lambda s: s["aps"][ap]["ssid"] == ssid, "reserved-name SSID reaches AP record")
            owner.check("arbitrary-ssid-key-visible-" + ssid,
                        snapshot["network"]["networks"].get(ssid, {}).get("ssid") == ssid
                        and snapshot["network"]["networks"][ssid]["existing"] is False, state=snapshot)
            bus.control("settings", path=PROFILE, settings=profile("Saved " + ssid, "802-11-wireless", ssid))
            snapshot = until(lambda s: s["profiles"].get(PROFILE, {}).get("ssid") == ssid, "reserved-name saved SSID")
            owner.check("arbitrary-ssid-key-saved-" + ssid,
                        snapshot["network"]["profiles"].get(ssid) is True and snapshot["network"]["networks"][ssid]["existing"] is True,
                        state=snapshot)
        for path in (device, other):
            bus.control("change", path=path, iface=NM + ".Device", props={"State": 100})
        bus.control("settings", path=PROFILE, settings=profile("Burst final"))
        bus.control("change", path=ap, iface=NM + ".AccessPoint", props={"Ssid": list(b"Fixture")})
        until(lambda s: s["profiles"].get(PROFILE, {}).get("id") == "Burst final"
              and s["network"]["networks"].get("Fixture"), "restore after byte cases")
        bus.control("delay", path=device, method="GetAll")
        before = len(calls("GetAll", device))
        ipc("reconcileDevice", device)
        wait_for(lambda: len(calls("GetAll", device)) == before + 2, "held base/wireless reconciliation")
        bus.control("signal", path=device, iface=NM + ".Device.Wireless", member="AccessPointRemoved", signature="(o)", args=[spare])
        bus.control("release")
        until(lambda s: spare not in s["devices"][device]["accessPoints"], "late inventory cannot resurrect removed AP")
        owner.check("ap-inventory-removal-tombstone", True)
        bus.control("delay", path=ap, method="Get")
        before = len(calls("Get", ap))
        bus.control("change", path=ap, iface=NM + ".AccessPoint", invalidated=["Strength"])
        wait_for(lambda: len(calls("Get", ap)) == before + 1, "single owned invalidation")
        bus.control("change", path=ap, iface=NM + ".AccessPoint", props={"Strength": 88})
        bus.control("release")
        until(lambda s: s["devices"][device]["wifiSignal"] == "88", "newer signal wins invalidated read")
        owner.check("one-invalidation-read-newer-signal-wins", len(calls("Get", ap)) == before + 1)
        bus.control("deny", path=ap, method="Get")
        before = len(calls("Get", ap))
        bus.control("change", path=ap, iface=NM + ".AccessPoint", invalidated=["Strength"])
        wait_for(lambda: len(calls("Get", ap)) == before + 1, "failed AP invalidation read")
        until(lambda s: "Strength" not in s["aps"].get(ap, {}), "invalidated AP field is unavailable")
        bus.control("allow", path=ap, method="Get")
        until(lambda s: s["network"]["networks"].get("Fixture", {}).get("signal") == 88,
              "shared interface retry restores AP fact at network consumer")
        owner.check("invalidation-read-failure-recovers-consumer", True)
        profile_enumerations = len(calls("ListConnections"))
        bus.control("configure", scan="before-reply")
        operation = ipc("scan", device).stdout.strip()
        until(lambda s: any(o["id"] == operation and o["status"] == "completed" for o in s["operations"]), "LastScan before request reply")
        owner.check("lastscan-race-no-profile-reload", len(calls("ListConnections")) == profile_enumerations)
        bus.control("deny", path=ROOT, method="AddAndActivateConnection")
        messages = json.loads((SOURCE / "Assets/Translations/en.json").read_text())["wifi"]["enterprise"]
        # Both unchanged facade call shapes share one typed NM settings boundary.
        # a{sv} does not carry a schema for its variant payloads: an untyped JS
        # string array otherwise becomes av rather than NM's required as.
        for legacy in (False, True):
            ssid = "Typed EAP " + str(legacy)
            if legacy:
                # The older password sheet derives security from its AP entry.
                bus.control("change", path=ap, iface=NM + ".AccessPoint", props={"Ssid": list(ssid.encode()), "RsnFlags": 0x200})
                until(lambda s: s["network"]["networks"].get(ssid, {}).get("security") == "wpa2-eap", "legacy enterprise AP")
            before_requests = len(calls("AddAndActivateConnection"))
            enterprise = {"eap": "ttls", "phase2": "pap", "anonIdentity": "anonymous@example.invalid",
                          "caCert": "/fixture-ca.pem", "domainMatch": "Radius.Example.org; radius2.example.org"}
            for field, message in (("caCert", "error-ca-required"), ("domainMatch", "error-server-required")):
                shape = field + "-" + ("legacy" if legacy else "manual")
                ipc("wifiConnect", json.dumps(dict(legacy=legacy, ssid=ssid, hidden=not legacy,
                    identity="fixture@example.invalid", enterprise=enterprise | {field: ""})))
                until(lambda s: not s["network"]["connecting"] and bool(s["network"]["error"]), "refusal clears busy " + shape)
                owner.check("enterprise-refused-" + shape, state()["network"]["error"] == messages[message]
                            and len(calls("AddAndActivateConnection")) == before_requests,
                            error=state()["network"]["error"], calls=calls("AddAndActivateConnection")[before_requests:])
            ipc("wifiConnect", json.dumps(dict(legacy=legacy, ssid=ssid, hidden=not legacy,
                identity="fixture@example.invalid", enterprise=enterprise)))
            wait_for(lambda: len(calls("AddAndActivateConnection")) > before_requests, "typed enterprise wire request")
            request = calls("AddAndActivateConnection")[-1]
            until(lambda s: not s["network"]["connecting"] and bool(s["network"]["error"]), "rejected enterprise request clears busy")
            types = request["variantTypes"]
            settings = request["settings"]
            owner.check("enterprise-hidden-wire-contract-" + ("legacy" if legacy else "manual"),
                        len(calls("AddAndActivateConnection")) == before_requests + 1
                        and types["802-1x"]["eap"] == "as" and types["802-1x"]["ca-cert"] == "ay"
                        and types["802-1x"]["domain-match"] == "s"
                        and settings["802-1x"]["domain-match"] == "radius.example.org;radius2.example.org"
                        and "system-ca-certs" not in settings["802-1x"]
                        and types["802-11-wireless"]["ssid"] == "ay" and types["802-11-wireless"]["hidden"] == "b"
                         and settings["802-1x"]["eap"] == ["ttls"] and settings["802-1x"]["phase2-auth"] == "pap"
                         and bytes(settings["802-1x"]["ca-cert"]) == b"file:///fixture-ca.pem\0"
                         and settings["802-11-wireless"]["hidden"] == (not legacy), request=request)
        for certificate in ("file:///already-a-uri.pem", "pkcs11:object=fixture-ca"):
            ipc("wifiConnect", json.dumps(dict(ssid="Certificate scheme fixture", security="wpa2-eap",
                identity="fixture@example.invalid", enterprise={"caCert": certificate, "domainMatch": "radius.example.org"})))
            wait_for(lambda: bytes(calls("AddAndActivateConnection")[-1]["settings"]["802-1x"]["ca-cert"]) == certificate.encode() + b"\0",
                     "explicit certificate scheme preserved")
            until(lambda s: not s["network"]["connecting"], "scheme request settled")
            owner.check("certificate-scheme-preserved-" + certificate.split(":", 1)[0], True)
        before_requests = len(calls("AddAndActivateConnection"))
        for name, enterprise, code in (
                ("missing-ca", {"domainMatch": "radius.example.org"}, "enterprise-ca-required"),
                ("missing-server", {"caCert": "/fixture-ca.pem"}, "enterprise-server-required")):
            direct = json.loads(ipc("activateWifi", json.dumps(dict(ssid="Direct fixture", device=device,
                identity="fixture@example.invalid", enterprise=enterprise))).stdout)
            until(lambda s: any(o["id"] == direct["id"] for o in s["operations"]), "direct refusal settles " + name)
            results = [o for o in state()["operations"] if o["id"] == direct["id"]]
            owner.check("enterprise-owner-refuses-" + name, direct["pendingAtReturn"] and len(results) == 1
                        and results[0]["status"] == "error" and results[0]["error"] == code
                        and len(calls("AddAndActivateConnection")) == before_requests, direct=direct, results=results)
        bus.control("signal", path=device, iface=NM + ".Device.Wireless", member="AccessPointRemoved", signature="(o)", args=[spare])
        bus.control("signal", path=other, iface=NM + ".Device.Wireless", member="AccessPointRemoved", signature="(o)", args=[spare])
        until(lambda s: s["counts"]["accessPoints"] == 1, "AP retirement")
        bus.control("change", path=ROOT, iface=NM, props={"Devices": [other]})
        until(lambda s: len(s["devices"]) == 1, "first device removal")
        owner.check("shared-linked-record-survives-first-reference", state()["counts"]["ipConfigs"] == 1)
        bus.control("change", path=ROOT, iface=NM, props={"Devices": []})
        until(lambda s: not s["devices"] and not s["ips"] and not s["aps"], "last reference retired")
        owner.check("last-reference-retires-linked-graph", True)
        bus.control("deny", path=PROFILE, method="GetSettings")
        bus.control("signal", path=PROFILE, iface=NM + ".Settings.Connection", member="Updated")
        until(lambda s: PROFILE not in s["profiles"], "permission loss clears summary")
        owner.check("permission-loss-does-not-retain-summary", True)
        bus.control("allow", path=PROFILE, method="GetSettings")
        bus.control("signal", path=PROFILE, iface=NM + ".Settings.Connection", member="Updated")
        until(lambda s: PROFILE in s["profiles"], "permission restoration on Updated")
        bus.control("deny", path=ROOT, method="ActivateConnection")
        operation = ipc("activate", PROFILE).stdout.strip()
        until(lambda s: any(o["id"] == operation and o["status"] == "error" for o in s["operations"]), "rejected activation")
        owner.check("request-error-never-accepted", not any(o["id"] == operation and o["status"] == "accepted" for o in state()["operations"]))
        bus.control("allow", path=ROOT, method="ActivateConnection")
        bus.control("configure", activation="pending", activationReply="hold")
        before_activation = len(calls("ActivateConnection"))
        operation = ipc("activate", PROFILE).stdout.strip()
        wait_for(lambda: len(calls("ActivateConnection")) == before_activation + 1, "in-flight activation")
        activation_calls = len(calls("ActivateConnection"))
        bus.control("lose")
        until(lambda s: not s["available"] and not s["profiles"] and not s["active"], "owner loss clears facts")
        terminal = [o for o in state()["operations"] if o["id"] == operation and o["status"] != "accepted"]
        owner.check("owner-loss-settles-inflight-once", len(terminal) == 1 and not terminal[0]["ok"])
        bus.control("appear")
        until(lambda s: s["available"] and PROFILE in s["profiles"], "new owner after loss")
        owner.check("no-command-replay-after-owner-loss", len(calls("ActivateConnection")) == activation_calls)
        old_epoch = state()["epoch"]
        enumerations = len(calls("ListConnections"))
        bus.control("restart")
        until(lambda s: s.get("epoch", 0) > old_epoch and s.get("profiles", {}).get(PROFILE, {}).get("id") == "Burst final", "new-owner reused paths")
        owner.check("one-new-owner-seed", len(calls("ListConnections")) == enumerations + 1)
        bus.control("delay", path=PROFILE, method="GetSettings")
        before = len(calls("GetSettings", PROFILE))
        bus.control("settings", path=PROFILE, settings=profile("Removed in flight"))
        wait_for(lambda: len(calls("GetSettings", PROFILE)) > before, "removal held read")
        bus.control("remove", path=PROFILE)
        bus.control("release")
        until(lambda s: PROFILE not in s["profiles"], "profile remains removed")
        owner.check("remove-during-getsettings", PROFILE not in state()["profiles"])
        native_read_matrix(owner, bus, ipc, state, until, calls)
        until(lambda s: not s["refreshing"], "settled before focused owner scheduling")
        owner.check("focused-deferred-refresh-accepts-explicit-intent",
                    ipc("beginDeferredRefreshControl").stdout.strip() == "true")
        until(lambda s: s["diagnostics"]["deferredRefreshCallbacks"] == 1 and not s["refreshing"],
              "capture actual old-session deferred refresh after reads settle")
        owner.check("focused-deferred-refresh-successor-explicit-intent",
                    ipc("replaceDeferredRefreshOwner").stdout.strip() == "true")
        until(lambda s: s["diagnostics"]["deferredRefreshCallbacks"] == 2 and not s["refreshing"],
              "capture actual successor deferred refresh before old dispatch")
        refresh_control = json.loads(ipc("deferredRefreshControl").stdout)
        for name in ("coalesced", "revoked", "oldPreservesNew", "oldDoesNotRequestSweep", "activeReadQuery",
                     "newAdmitted", "explicitConsumesQueue", "explicitStillPending"):
            owner.check("focused-deferred-refresh-" + name, refresh_control[name], control=refresh_control)
        until(lambda s: s["available"] and not s["refreshing"], "focused successor refresh settles")
        terminal = [o["id"] for o in state()["operations"] if o["status"] != "accepted"]
        owner.check("all-terminal-callbacks-exactly-once", len(terminal) == len(set(terminal)))
        bus.control("deny", path=ROOT, method="GetAll")
        before = len(calls("GetAll", ROOT))
        ipc("reconcileManager")
        wait_for(lambda: len(calls("GetAll", ROOT)) > before, "failed manager reconciliation")
        wait_for(lambda: ipc("retireManager").stdout.strip() == "true", "retire a live manager with an armed retry")
        retired = state()["reads"]["manager"]
        owner.check("retirement-cancels-interface-retry", not retired["live"] and not retired["pending"])
        ipc("stop")
        owner.check("normal-backend-exit", child.wait(timeout=10) == 0)
        log = (owner.work / "backend-shell.log").read_text()
        errors = re.findall(r"[^\n]*(?:TypeError|ReferenceError|Binding loop|Cannot create NetworkManager|Cannot create new component)[^\n]*", log)
        owner.check("no-runtime-exceptions-or-binding-loops", not errors, errors=errors)
        warnings = [line for line in log.splitlines() if "DBusUtils::textFromBytes" in line
                    or "Created graphical object was not placed in the graphics scene" in line]
        owner.check("no-byte-decoder-or-graphical-record-warnings", not warnings, warnings=warnings)
    except BaseException as error:
        owner.receipt["error"] = repr(error)
        if "bus" in locals():
            (owner.work / "fixture-calls.json").write_text(json.dumps(bus.control("calls"), indent=2))
        raise
    finally:
        owner.complete()


if __name__ == "__main__":
    main()
