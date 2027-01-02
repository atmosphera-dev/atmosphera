#!/usr/bin/env python3
"""Drive both production enterprise Wi-Fi forms against a controlled NM peer."""
import argparse
import json
from pathlib import Path
import shutil
import sys

from nm_test_support import GuestRun, PrivateBus, SOURCE, run, wait_for
from qml_probe import bootstrap_fixture, inject_probe

NM = "org.freedesktop.NetworkManager"
ROOT = "/org/freedesktop/NetworkManager"
DEVICE, AP = ROOT + "/Devices/10", ROOT + "/AccessPoint/1"
WPA2_EAP, WPA2_PSK, SAE = 0x200, 0x100, 0x400
TAB = "Modules/Panels/Settings/Tabs/Connections/WifiSubTab.qml"
VALUES = {"identity": "user@example.org", "password": "synthetic-only"}
CA, SERVER = "/fixture/campus-ca.pem", "Radius.Example.org"

# Only one row is ever listed, so the delegate can publish itself.
ROW_PROBE = r'''
  Component.onCompleted: root.nmTestRow = networkItem
  function nmTestFields() {
    return {open: root.passwordSsid === modelData.ssid && !networkItem.isBusy, content: passwordLayout, row: deviceLayout, bounds: networkItem,
      ca: caCertInput.inputItem || caCertInput, server: typeof serverNameInput === "undefined" ? null : serverNameInput.inputItem,
      anonymous: anonIdentityInput.inputItem || anonIdentityInput, identity: identityInput.inputItem || identityInput,
      password: pwdInput.inputItem || pwdInput};
  }
'''
FORM_PROBE = r'''
  property var nmTestRow: null
  function nmTestFields(form) {
    if (form === "inline")
      return nmTestRow ? nmTestRow.nmTestFields() : {open: false};
    return {open: addNetworkPopup.opened, content: addNetworkContent, opener: addHiddenMouseArea,
      scroll: typeof addNetworkScroll === "undefined" ? null : addNetworkScroll,
      ssid: customSsidInput.inputItem, ca: customCaCertInput.inputItem,
      server: typeof customServerNameInput === "undefined" ? null : customServerNameInput.inputItem,
      anonymous: customAnonIdentityInput.inputItem, identity: customIdentityInput.inputItem,
      password: customPasswordInput.inputItem};
  }
  function nmTestSecurity(security, hidden) {
    addNetworkPopup.customSecurityKey = security;
    addNetworkPopup.customIsHidden = hidden;
  }
'''


def retired_row_warning(tab):
    """The one known warning: a connected row's button outlives its modelData."""
    binding = "visible: !modelData.connected && NetworkService.connectingTo !== modelData.ssid"
    lines = [number for number, line in enumerate(tab.read_text().splitlines(), 1) if binding in line]
    assert len(lines) == 1, "the row's Connect button moved; recheck this warning"
    return f"@{TAB}[{lines[0]}:-1]: ReferenceError: modelData is not defined"


class Forms:
    def __init__(self, owner):
        self.owner = owner
        self.bus = PrivateBus(owner)
        self.serial = 0
        self.messages = json.loads((SOURCE / "Assets/Translations/en.json").read_text())["wifi"]["enterprise"]
        self.bus.control("configure", add="saved", activation="success")
        self.bus.control("put", path=AP, iface=NM + ".AccessPoint", props={
            "Ssid": ["ay", list(b"Initial network")], "Strength": ["y", 70], "Frequency": ["u", 5180],
            "Flags": ["u", 1], "WpaFlags": ["u", 0], "RsnFlags": ["u", WPA2_PSK]})
        self.bus.control("put", path=DEVICE, iface=NM + ".Device", props={
            "Interface": ["s", "controlled-wifi"], "DeviceType": ["u", 2], "State": ["u", 30],
            "HwAddress": ["s", "02:00:00:00:00:01"], "ActiveConnection": ["o", "/"],
            "Ip4Config": ["o", "/"], "Ip6Config": ["o", "/"]})
        self.bus.control("put", path=DEVICE, iface=NM + ".Device.Wireless", props={
            "Bitrate": ["u", 54000], "ActiveAccessPoint": ["o", "/"], "AccessPoints": ["ao", [AP]], "LastScan": ["x", 100]})
        self.bus.control("change", path=ROOT, iface=NM, props={"Devices": [DEVICE]})
        self.shell = owner.work / "shell"
        shutil.copytree(SOURCE, self.shell, ignore=shutil.ignore_patterns(".git", ".envrc", "__pycache__"))
        tab = self.shell / TAB
        text = inject_probe(tab.read_text(), ROW_PROBE, root_id="networkItem")
        tab.write_text(inject_probe(text, FORM_PROBE, root_id="root"))
        (self.shell / "shell.qml").write_text(bootstrap_fixture(
            (SOURCE / "Scripts/dev/fixtures/nm-enterprise-form.qml").read_text()))
        self.env = dict(self.bus.env, ATMOSPHERA_DEBUG="0", DISPLAY="")
        self.child = owner.launch(["qs", "-p", self.shell, "--no-color"], "form-shell", self.env)
        wait_for(self.ready, "form window and NM seed", seconds=60)

    def ready(self):
        assert self.child.poll() is None, "form shell exited; read form-shell.log"
        result = run(["qs", "ipc", "--pid", self.child.pid, "call", "nmForm", "ready"], env=self.env, check=False)
        return result.returncode == 0 and result.stdout.strip() == "true"

    def ipc(self, method, *values):
        return run(["qs", "ipc", "--pid", self.child.pid, "call", "nmForm", method, *values], env=self.env).stdout.strip()

    def state(self, form):
        return json.loads(self.ipc("state", form))

    def calls(self, member):
        return [call for call in self.bus.control("calls") if call["method"] == member]

    def advertise(self, security, flags=1):
        self.serial += 1
        ssid = "Network " + str(self.serial)
        self.bus.control("change", path=AP, iface=NM + ".AccessPoint",
                         props={"Ssid": list(ssid.encode()), "Flags": flags, "RsnFlags": security})
        wait_for(lambda: [row["ssid"] for row in json.loads(self.ipc("rows"))] == [ssid], "advertised network row")
        return ssid

    def press_row(self):
        wait_for(lambda: self.ipc("pressRow") == "true", "row Connect button")

    def fill(self, form, name, text):
        # The previous field may hand its focus on when it is left.
        self.ipc("clickField", form, name)
        focus = self.state(form)["focus"]
        self.owner.check(f"{form}-{self.serial}-click-focuses-{name}", focus == [name], focus=focus)
        self.ipc("clear")
        if text:
            self.ipc("type", text)
        values = self.state(form)["values"]
        self.owner.check(f"{form}-{self.serial}-typed-into-{name}", values[name] == text, values=values)

    def open(self, form, security, hidden=False):
        """Return the SSID the form will submit, with the form open and empty."""
        rsn = {"wpa2-eap": WPA2_EAP, "wpa2-psk": WPA2_PSK, "sae": SAE}.get(security, 0)
        ssid = self.advertise(rsn, 0 if security == "open" else 1)
        if form == "inline":
            self.press_row()
        else:
            ssid += " added"
            self.ipc("openPopup", security, "true" if hidden else "false")
        wait_for(lambda: self.state(form)["open"], form + " form opens")
        if form == "popup":
            self.fill(form, "ssid", ssid)
            # Reopening keeps the last enterprise values, as it did before.
            values = self.state(form)["values"]
            for name in ("ca", "server"):
                if security.endswith("-eap") and values.get(name):
                    self.fill(form, name, "")
        return ssid

    def submit(self, form, path):
        if path == "button":
            assert self.ipc("pressConnect", form) == "true", "Connect button is not enabled"
        else:
            self.ipc("clickField", form, path)
            self.ipc("enter")

    def not_sent(self, name, form, before):
        state = self.state(form)
        if not state["open"]:
            # Keep what was sent as evidence that the password was offered.
            wait_for(lambda: len(self.calls("AddAndActivateConnection")) > before, "request from a closed form")
        requests = self.calls("AddAndActivateConnection")[before:]
        self.owner.check(name, state["open"] and not requests, state=state, requests=requests)
        return state

    def refused(self, name, form, before, message, values):
        state = self.not_sent(name + "-refused-without-request", form, before)
        self.owner.check(name + "-shows-the-problem", state["error"] == self.messages[message], state=state)
        wait_for(lambda: self.state(form)["fits"], name + " whole form visible with its message")
        self.owner.check(name + "-keeps-input", {key: state["values"][key] for key in values} == values, state=state)

    def accepted(self, form, before):
        wait_for(lambda: len(self.calls("AddAndActivateConnection")) > before, "new profile request")
        settled = wait_for(lambda: (value if not (value := self.state(form))["connecting"] else None), "connection settles")
        requests = self.calls("AddAndActivateConnection")[before:]
        assert not settled["open"] and not settled["lastError"], settled
        assert len(requests) == 1, requests
        return requests[0]


def row_fields(forms, case):
    """The row's text fields are one kind of field, in one keyboard order."""
    # Qt gives a password field no accessible name, whatever is set.
    names = {"ca": forms.messages["ca-cert"], "server": forms.messages["server-name"],
             "anonymous": forms.messages["anonymous-identity"], "identity": forms.messages["username"], "password": ""}
    looks = {name: json.loads(forms.ipc("look", name)) for name in names}
    first, tops = looks["ca"], [look["top"] for look in looks.values()]
    gaps = [below - above - first["height"] for above, below in zip(tops, tops[1:])]
    forms.owner.check(case + "-fields-look-alike", all((look["left"], look["height"], look["radius"]) == (first["left"], first["height"], first["radius"])
                      for look in looks.values()) and max(gaps) - min(gaps) < 0.5, looks=looks, gaps=gaps)
    forms.owner.check(case + "-fields-are-named", {name: look["name"] for name, look in looks.items()} == names, looks=looks)
    for field, key, focus in (("anonymous", "enter", ["identity"]), ("anonymous", "tab", ["identity"]), ("identity", "enter", ["password"]),
                              ("identity", "tab", ["password"]), ("server", "enter", ["server"]), ("ca", "enter", ["ca"]),
                              ("ca", "backtab", ["server"]), ("anonymous", "backtab", ["server"]), ("identity", "backtab", ["server"]),
                              ("password", "backtab", ["server"]), ("server", "tab", [])):
        forms.ipc("clickField", "inline", field)
        forms.ipc(key)
        state = forms.state("inline")
        forms.owner.check(f"{case}-{key}-in-{field}", state["focus"] == focus and state["open"], state=state)


def enterprise(forms, form, path):
    name = f"{form}-{path}"
    ssid = forms.open(form, "wpa2-eap", hidden=form == "popup")
    before = len(forms.calls("AddAndActivateConnection"))
    if form == "inline":
        row_fields(forms, name)
    for field, text in VALUES.items():
        forms.fill(form, field, text)
    # Leaving the filled password field is not a submission.
    forms.ipc("clickField", form, "ca")
    left = forms.not_sent(name + "-leaving-password-does-not-submit", form, before)
    forms.owner.check(name + "-no-error-before-submitting", not left["error"], state=left)
    forms.submit(form, path)
    forms.refused(name + "-missing-ca", form, before, "error-ca-required", VALUES)
    forms.fill(form, "ca", CA)
    forms.submit(form, path)
    forms.refused(name + "-missing-server", form, before, "error-server-required", VALUES | {"ca": CA})
    # Going from the username straight to the server name must not hand the
    # typed text to the password field.
    forms.ipc("clickField", form, "identity")
    forms.fill(form, "server", SERVER)
    forms.submit(form, path)
    request = forms.accepted(form, before)
    eap, types = request["settings"]["802-1x"], request["variantTypes"]["802-1x"]
    forms.owner.check(name + "-valid-input-is-sent", bytes(request["settings"]["802-11-wireless"]["ssid"]).decode() == ssid
                      and request["settings"]["802-11-wireless"]["hidden"] == (form == "popup")
                      and request["settings"]["802-11-wireless-security"]["key-mgmt"] == "wpa-eap"
                      and eap == {"eap": ["peap"], "phase2-auth": "mschapv2", **VALUES,
                                  "ca-cert": list(f"file://{CA}".encode() + b"\0"), "domain-match": SERVER.lower()}
                      and types["ca-cert"] == "ay" and types["domain-match"] == "s", request=request)


def personal(forms, form, security, path, hidden=False):
    ssid = forms.open(form, security, hidden)
    before = len(forms.calls("AddAndActivateConnection"))
    forms.fill(form, "password", VALUES["password"])
    if path == "leave":
        forms.ipc("clickField", form, "ssid")
    else:
        forms.submit(form, path)
    request = forms.accepted(form, before)
    settings = request["settings"]
    forms.owner.check(f"{form}-{security}-{path}-connects", bytes(settings["802-11-wireless"]["ssid"]).decode() == ssid
                      and settings["802-11-wireless"]["hidden"] == hidden and "802-1x" not in settings
                      and settings["802-11-wireless-security"] == {
                          "key-mgmt": "sae" if security == "sae" else "wpa-psk", "psk": VALUES["password"]}, request=request)


def open_networks(forms):
    before = len(forms.calls("AddAndActivateConnection"))
    ssid = forms.advertise(0, 0)
    forms.press_row()
    request = forms.accepted("inline", before)
    forms.owner.check("inline-open-connects", bytes(request["settings"]["802-11-wireless"]["ssid"]).decode() == ssid
                      and "802-11-wireless-security" not in request["settings"], request=request)
    ssid = forms.open("popup", "open", hidden=True)
    before += 1
    forms.ipc("enter")
    request = forms.accepted("popup", before)
    forms.owner.check("popup-open-hidden-connects", bytes(request["settings"]["802-11-wireless"]["ssid"]).decode() == ssid
                      and request["settings"]["802-11-wireless"]["hidden"]
                      and "802-11-wireless-security" not in request["settings"], request=request)


def short_screen(forms):
    """The popup on a screen that is too short for every field."""
    def resize(height):
        forms.ipc("resize", str(height))
        wait_for(lambda: forms.ipc("pageHeight") == str(height), "window height")
    resize(700)
    ssid = forms.open("popup", "wpa2-eap")
    before = len(forms.calls("AddAndActivateConnection"))
    forms.fill("popup", "identity", VALUES["identity"])
    forms.owner.check("short-screen-password-starts-below", forms.ipc("reaches", "password") == "false")
    forms.ipc("wheelDown")
    wait_for(lambda: forms.ipc("reaches", "password") == "true", "wheel brings the password field into view")
    forms.fill("popup", "password", VALUES["password"])
    forms.submit("popup", "button")
    forms.refused("short-screen-missing-ca", "popup", before, "error-ca-required", VALUES)
    forms.fill("popup", "ca", CA)
    forms.fill("popup", "server", SERVER)
    forms.submit("popup", "button")
    request = forms.accepted("popup", before)
    forms.owner.check("short-screen-valid-input-is-sent", bytes(request["settings"]["802-11-wireless"]["ssid"]).decode() == ssid
                      and request["settings"]["802-1x"]["domain-match"] == SERVER.lower(), request=request)
    resize(1000)


def saved(forms):
    ssid = forms.advertise(WPA2_EAP)
    path = ROOT + "/Settings/50"
    forms.bus.control("put", path=path, iface=NM + ".Settings.Connection", settings={
        "connection": {"uuid": "saved-enterprise", "id": ssid, "type": "802-11-wireless"},
        "802-11-wireless": {"ssid": list(ssid.encode())}, "802-11-wireless-security": {"key-mgmt": "wpa-eap"}})
    forms.bus.control("signal", path=ROOT + "/Settings", iface=NM + ".Settings", member="NewConnection", signature="(o)", args=[path])
    wait_for(lambda: json.loads(forms.ipc("rows"))[0]["existing"], "saved enterprise row")
    added, activated = len(forms.calls("AddAndActivateConnection")), len(forms.calls("ActivateConnection"))
    forms.press_row()
    wait_for(lambda: len(forms.calls("ActivateConnection")) > activated, "saved profile activation")
    state = wait_for(lambda: (value if not (value := forms.state("inline"))["connecting"] else None), "saved connection settles")
    requests = forms.calls("ActivateConnection")[activated:]
    forms.owner.check("saved-enterprise-connects-unchanged", len(requests) == 1 and requests[0]["profile"] == path
                      and not state["open"] and not state["lastError"]
                      and len(forms.calls("AddAndActivateConnection")) == added, state=state, requests=requests)


def finish(owner, bus):
    """Keep the peer's call log, then stop everything this run started, whatever fails."""
    primary = sys.exception()
    try:
        if bus:
            (owner.work / "fixture-calls.json").write_text(json.dumps(bus.control("calls"), indent=2))
    except Exception as error:
        if primary is None:
            owner.receipt["error"] = repr(error)
            raise
        primary.add_note("the peer's call log was not kept: " + repr(error))
    finally:
        owner.complete()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--guest-profile", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    owner = GuestRun(args.guest_profile, args.work)
    forms = None
    try:
        forms = Forms(owner)
        for form, path in (("inline", "button"), ("inline", "password"),
                           ("popup", "button"), ("popup", "password"), ("popup", "ssid")):
            enterprise(forms, form, path)
        for form, security, path in (("inline", "wpa2-psk", "password"), ("inline", "sae", "button"),
                                     ("popup", "wpa2-psk", "password"), ("popup", "wpa2-psk", "leave"), ("popup", "sae", "button")):
            personal(forms, form, security, path, hidden=form == "popup")
        open_networks(forms)
        short_screen(forms)
        saved(forms)
        forms.ipc("stop")
        owner.check("normal-form-exit", forms.child.wait(timeout=10) == 0)
        log = (owner.work / "form-shell.log").read_text()
        known = retired_row_warning(forms.shell / TAB)
        errors = [line for line in log.splitlines() if ("TypeError" in line or "ReferenceError" in line)
                  and not line.endswith(known)]
        owner.check("no-new-runtime-exceptions", not errors, errors=errors)
    except BaseException as error:
        owner.receipt["error"] = repr(error)
        raise
    finally:
        finish(owner, forms and forms.bus)


if __name__ == "__main__":
    main()
