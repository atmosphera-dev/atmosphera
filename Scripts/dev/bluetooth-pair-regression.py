#!/usr/bin/env python3
"""Drive the pairing CLI against an isolated, event-driven BlueZ service."""

import importlib.util
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import tempfile

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib
from fixtures.event_session import private_session
from fixtures.source_delivery import link_or_copy


SOURCE = Path(__file__).resolve().parents[2]
HELPER = SOURCE / "Scripts/python/src/network/bluetooth-pair.py"
ADDRESS = "00:11:22:33:44:55"
DEVICE_PATH = "/org/bluez/hci0/dev_00_11_22_33_44_55"
DBUS = "org.freedesktop.DBus"
OBJECTS = DBUS + ".ObjectManager"
PROPERTIES = DBUS + ".Properties"
DEVICE = "org.bluez.Device1"
AGENT = "org.bluez.Agent1"
ERROR = "org.bluez.Error."
OTHER_AGENT = "the desktop's own agent"
STAGES = ("early", "trusting", "retrusted", "unclaimed", "connected", "dropped", "connecting", "linked", "joined")
# Codes the fake BlueZ or the user supplies. None may reach a log.
CODES = ("0123", "456789", "100200", "31415", "271828")
CONSENT = {
    "confirm": ("RequestConfirmation", GLib.Variant("(ou)", (DEVICE_PATH, 100200))),
    "authorize": ("RequestAuthorization", GLib.Variant("(o)", (DEVICE_PATH,))),
    "service": ("AuthorizeService", GLib.Variant("(os)", (DEVICE_PATH, "0000110b-0000-1000-8000-00805f9b34fb"))),
}
ACTIONS = {"accept": None, "reject": "Rejected", "signal": "Canceled", "eof": "Canceled",
           "timeout": "Canceled", "revoke": "Canceled"}
BLUEZ_XML = """
<node>
  <interface name="org.freedesktop.DBus.ObjectManager">
    <method name="GetManagedObjects"><arg type="a{oa{sa{sv}}}" direction="out"/></method>
    <signal name="InterfacesAdded"><arg type="o"/><arg type="a{sa{sv}}"/></signal>
  </interface>
  <interface name="org.bluez.AgentManager1">
    <method name="RegisterAgent"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
    <method name="RequestDefaultAgent"><arg type="o" direction="in"/></method>
    <method name="UnregisterAgent"><arg type="o" direction="in"/></method>
  </interface>
  <interface name="org.bluez.Device1">
    <method name="Pair"/><method name="CancelPairing"/><method name="Connect"/><method name="Disconnect"/>
  </interface>
  <interface name="org.freedesktop.DBus.Properties">
    <method name="GetAll"><arg type="s" direction="in"/><arg type="a{sv}" direction="out"/></method>
    <method name="Set"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/></method>
    <signal name="PropertiesChanged"><arg type="s"/><arg type="a{sv}"/><arg type="as"/></signal>
  </interface>
</node>
"""


def load_helper():
    spec = importlib.util.spec_from_file_location("pairing_helper", HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_units():
    helper = load_helper()
    assert helper.parse_args([ADDRESS.lower(), "30", "4", "1.5"]) == (ADDRESS, 30, 4, 1.5, "")
    assert helper.parse_args([ADDRESS, "30", "4", "1.5", "/first"])[4] == "/first"
    assert helper.parse_args([ADDRESS, "10", "4", "1"])[1] == 45
    assert helper.pin_reply("RequestPinCode", "0123").unpack() == ("0123",)
    assert helper.pin_reply("RequestPasskey", "001234").unpack() == (1234,)
    for bad_pin in ("1234567", "１２３４", "ABC"):
        try:
            helper.pin_reply("RequestPasskey", bad_pin)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Accepted invalid passkey {bad_pin!r}")
    for options in ((ADDRESS, "1e308", "1", "1"), (ADDRESS, "30", "1", "1e308")):
        try:
            helper.parse_args(options)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Accepted unrepresentable clock arguments {options!r}")
    check_prompt_units(helper)
    check_trust_units(helper)
    devices = {
        "/first": {DEVICE: {"Address": ADDRESS, "Adapter": "/hci0"}},
        "/second": {DEVICE: {"Address": ADDRESS, "Adapter": "/hci1"}},
        "/hci1": {helper.ADAPTER: {"Powered": True}},
    }
    assert helper.find_device(devices, ADDRESS)[0] == "/second"
    assert helper.find_device(devices, "00:00:00:00:00:00") is None
    assert helper.find_device(devices, ADDRESS, "/first")[0] == "/first"
    assert helper.find_device(devices, ADDRESS, "/gone") is None
    assert helper.find_device(devices, ADDRESS, "/hci1") is None


def check_prompt_units(helper):
    describe = helper.describe_prompt
    assert describe("RequestPinCode", ("/d",)) == {"kind": "pin"}
    assert describe("RequestPasskey", ("/d",)) == {"kind": "passkey"}
    assert describe("RequestConfirmation", ("/d", 12)) == {"kind": "confirm", "code": "000012"}
    assert describe("RequestAuthorization", ("/d",)) == {"kind": "authorize"}
    assert describe("AuthorizeService", ("/d", "uuid")) == {"kind": "service", "service": "uuid"}
    assert describe("DisplayPinCode", ("/d", "0a")) == {"kind": "display", "code": "0a"}
    assert describe("DisplayPasskey", ("/d", 12, 3)) == {"kind": "display", "code": "000012", "entered": 3}
    pin, confirm = {"id": 1, "kind": "pin"}, {"id": 1, "kind": "confirm"}
    assert helper.parse_answer(b'{"id": 1, "accept": true, "value": "0123"}', pin) == (True, "0123")
    assert helper.parse_answer(b'{"id": 1, "accept": false}', pin) == (False, None)
    assert helper.parse_answer(b'{"id": 1, "accept": true}', confirm) == (True, None)
    for line in UNUSABLE_ANSWERS:
        assert helper.parse_answer(line, confirm) is None, line
    for line in (b'{"id": 1, "accept": true}', b'{"id": 1, "accept": true, "value": 123}'):
        assert helper.parse_answer(line, pin) is None, line


def check_trust_units(helper):
    after = helper.trust_after
    assert after("own", {"Trusted": False}) == "none"
    assert after("own", {"Trusted": True}) == after("own", {"Paired": False}) == "own"
    assert after("requested", {"Trusted": False}) == after("withdrawn", {"Paired": True}) == "withdrawn"
    # Before the reply, a new trust can be this one or somebody else's.
    assert after("withdrawn", {"Trusted": True}) == after("requested", {"Trusted": True}) == "requested"
    assert after("none", {"Trusted": True}) == after("none", {"Trusted": False}) == "none"
    assert [helper.trust_confirmed(trust) for trust in ("none", "requested", "withdrawn")] == ["none", "own", "none"]
    leaves = helper.leaves_connection
    assert leaves(True, True, False) and leaves(True, None, True)
    assert not (leaves(False, True, True) or leaves(True, None, False))


# Each would accept prompt 1 if its defect were overlooked.
UNUSABLE_ANSWERS = (b'{"id": 2, "accept": true}', b'{"id": 0, "accept": true}', b'{"id": true, "accept": true}',
                    b'{"id": "1", "accept": true}', b'{"accept": true}', b'{"id": 1}', b'{"id": 1, "accept": 1}',
                    b'{"id": 1, "accept": true', b'[1, true]', b'yes', b'\xff', b'')


class MockBlueZ:
    def __init__(self, bus, case):
        self.bus = bus
        self.case = case
        # "<action>-<kind>" cases hold one consent request while Pair runs. A stage before that
        # moves it, or changes what happens around it:
        #   early       Pair finishes before the answer
        #   linked      Pair has connected the device
        #   joined      the device was connected before the attempt
        #   trusting    it comes while Trusted is being set
        #   retrusted   then another client withdraws that trust and grants its own
        #   unclaimed   the same, but it withdraws the trust before the reply
        #   connecting  it comes while Connect runs
        #   connected   then Connect succeeds
        #   dropped     then the connection is lost again
        self.stage, _, rest = case.partition("-")
        if self.stage not in STAGES:
            self.stage, rest = "", case
        self.action, _, kind = rest.partition("-")
        self.consent = kind if self.action in ACTIONS and kind in CONSENT else None
        self.early = self.stage == "early"
        self.trusting = self.stage in ("trusting", "retrusted", "unclaimed")
        self.connecting = self.stage in ("connected", "dropped", "connecting")
        self.trust_reply = None
        self.connect_reply = None
        self.expected_error = {"cancel": "Canceled", "closed-pin": "Canceled", "invalid-pin": "Rejected",
                               "qml-enter": "Rejected"}.get(case)
        if self.consent:
            self.expected_error = ACTIONS[self.action]
        self.answered = False
        self.prompts = []
        self.loop = GLib.MainLoop()
        self.agent = None
        self.agent_owner = None
        # Like BlueZ: the first is the default, and the next one takes over when it leaves.
        self.default_agents = [OTHER_AGENT]
        self.pair_request = None
        self.pair_tries = 0
        self.trail = []
        self.agent_errors = []
        self.exited = False
        self.received = b""
        self.properties = {"Address": GLib.Variant("s", ADDRESS),
                           "Paired": GLib.Variant("b", False),
                           "Bonded": GLib.Variant("b", False),
                           "ServicesResolved": GLib.Variant("b", False),
                           "Connected": GLib.Variant("b", False),
                           "Trusted": GLib.Variant("b", False)}
        if self.stage == "joined":
            self.properties["Connected"] = GLib.Variant("b", True)
        self.error = None
        self.connect_tries = 0
        node = Gio.DBusNodeInfo.new_for_xml(BLUEZ_XML)
        self.objects = [bus.register_object(path, interface, self.method, None, None)
                        for path, interface in zip(("/", "/org/bluez", DEVICE_PATH, DEVICE_PATH), node.interfaces)]
        self.owner_watch = bus.signal_subscribe(DBUS, DBUS, "NameOwnerChanged", "/org/freedesktop/DBus",
                                               None, Gio.DBusSignalFlags.NONE, self.owner_changed)

    def method(self, _bus, sender, _path, interface, method, arguments, invocation):
        try:
            self.dispatch(sender, interface, method, arguments.unpack(), invocation)
        except Exception as error:
            self.error = str(error)
            invocation.return_dbus_error("org.bluez.Error.Failed", self.error or "Mock assertion")
            self.loop.quit()

    def dispatch(self, sender, interface, method, args, invocation):
        if method == "GetManagedObjects":
            objects = {DEVICE_PATH: {DEVICE: self.properties}}
            if self.case == "late-device":
                GLib.idle_add(self.add_device)
                objects = {}
            elif self.case == "same-address":
                # Another adapter knows a device with this address, and only that adapter is on.
                objects["/org/bluez/hci1"] = {"org.bluez.Adapter1": {"Powered": GLib.Variant("b", True)}}
                objects["/org/bluez/hci1/other"] = {DEVICE: dict(self.properties,
                                                                 Adapter=GLib.Variant("o", "/org/bluez/hci1"))}
            invocation.return_value(GLib.Variant("(a{oa{sa{sv}}})", (objects,)))
        elif method == "RegisterAgent":
            self.trail.append(method)
            self.agent_owner, self.agent = sender, args[0]
            assert args[1] == "KeyboardDisplay", args
            self.default_agents.append(sender)
            invocation.return_value(None)
        elif method == "RequestDefaultAgent":
            assert (sender, args) == (self.agent_owner, (self.agent,)), args
            if self.case == "default-denied":
                invocation.return_dbus_error("org.freedesktop.DBus.Error.AccessDenied", "Not permitted")
                return
            self.default_agents.remove(sender)
            self.default_agents.insert(0, sender)
            invocation.return_value(None)
        elif method == "Pair":
            self.trail.append(method)
            self.pair_tries += 1
            assert sender == self.agent_owner, sender
            if self.case == "retry-pair" and self.pair_tries == 1:
                invocation.return_dbus_error("org.bluez.Error.InProgress", "Another client is connecting")
                return
            self.pair_request = invocation
            if self.case == "timely-bond":
                GLib.timeout_add(1000, self.report_bond)
            elif self.trusting or self.connecting:
                self.pair_success()
            elif self.consent:
                if self.stage == "linked":
                    self.set_connected()
                self.request_agent(*CONSENT[self.consent], self.consented)
            elif self.case == "display":
                self.request_agent("DisplayPinCode", GLib.Variant("(os)", (DEVICE_PATH, "31415")),
                                   lambda _reply: self.display_passkey(0))
            elif self.case != "timeout":
                self.request_agent(*CONSENT["confirm"], self.confirmed)
        elif method == "CancelPairing":
            self.trail.append(method)
            invocation.return_value(None)
        elif method == "Set":
            assert args[:2] == (DEVICE, "Trusted"), args
            self.trail.append("Trusted" if args[2] else "Untrusted")
            assert self.properties["Paired"].unpack(), self.trail
            self.properties["Trusted"] = GLib.Variant("b", args[2])
            if self.trusting and args[2]:
                self.trust_reply = invocation
                self.request_agent(*CONSENT[self.consent], self.consented)
            else:
                invocation.return_value(None)
        elif method == "GetAll":
            invocation.return_value(GLib.Variant("(a{sv})", (self.properties,)))
            if self.case == "late-device" and self.connect_tries:
                GLib.idle_add(self.set_connected)
        elif method == "Connect":
            self.trail.append(method)
            self.connect_tries += 1
            assert self.properties["Trusted"].unpack(), self.trail
            if self.case == "retry" and self.connect_tries == 1:
                invocation.return_dbus_error("org.bluez.Error.Failed", "Profile temporarily unavailable")
            elif self.connecting and self.connect_tries == 1:
                self.connect_reply = invocation
                self.request_agent(*CONSENT[self.consent], self.consented)
            else:
                if self.case != "late-device":
                    self.set_connected()
                invocation.return_value(None)
        elif method == "Disconnect":
            self.trail.append(method)
            self.cancel_pair()
            self.update("Connected", False)
            if self.connect_reply:
                self.connect_reply.return_dbus_error("org.bluez.Error.Failed", "br-connection-canceled")
            invocation.return_value(None)
        elif method == "UnregisterAgent":
            self.trail.append(method)
            assert args == (self.agent,), args
            self.default_agents.remove(sender)
            invocation.return_value(None)
        else:
            raise AssertionError((interface, method))

    def add_device(self):
        self.bus.emit_signal(None, "/", OBJECTS, "InterfacesAdded",
                             GLib.Variant("(oa{sa{sv}})", (DEVICE_PATH, {DEVICE: self.properties})))
        return GLib.SOURCE_REMOVE

    def update(self, key, value):
        state = GLib.Variant("b", value)
        self.properties[key] = state
        self.bus.emit_signal(None, DEVICE_PATH, PROPERTIES, "PropertiesChanged",
                             GLib.Variant("(sa{sv}as)", (DEVICE, {key: state}, [])))

    def set_connected(self):
        self.update("Connected", True)
        return GLib.SOURCE_REMOVE

    def cancel_pair(self):
        if self.pair_request:
            self.pair_request.return_dbus_error("org.bluez.Error.AuthenticationCanceled", "Cancelled")
            self.pair_request = None

    def owner_changed(self, _connection, _sender, _path, _interface, _signal, params):
        name, old, new = params.unpack()
        if self.pair_request and name == self.agent_owner and old and not new:
            self.trail.append("PairOwnerLost")
            self.cancel_pair()
            self.finish_if_settled()

    def request_agent(self, method, value, callback):
        self.trail.append(method)
        assert method != "AuthorizeService" or self.default_agents[0] == self.agent_owner, "Another agent was asked"
        self.answered = False
        self.bus.call(self.agent_owner, self.agent, AGENT, method, value, None,
                      Gio.DBusCallFlags.NONE, 8000, None, self.agent_response, (method, callback))

    def agent_response(self, bus, result, request):
        method, callback = request
        try:
            reply = bus.call_finish(result).unpack()
        except GLib.Error as error:
            self.agent_errors.append((method, Gio.DBusError.get_remote_error(error)))
            if not self.expected_error:
                self.error = str(error)
            self.finish_if_settled()
            return
        try:
            assert (self.answered or method.startswith("Display") or method == "Cancel"
                    or self.case.startswith("qml")), f"{method} returned before the user answered"
            callback(reply)
        except AssertionError as error:
            self.error = str(error)
            self.loop.quit()

    def consented(self, reply):
        assert reply == () and self.action == "accept", reply
        if self.pair_request:
            self.pair_success()

    def display_passkey(self, entered):
        """Show a passkey, report two typed digits, then end the display like BlueZ does."""
        following = self.display_done if entered == 2 else lambda _reply: self.display_passkey(entered + 1)
        self.request_agent("DisplayPasskey", GLib.Variant("(ouq)", (DEVICE_PATH, 271828, entered)), following)

    def display_done(self, _reply):
        if self.case == "display":
            self.end_display()

    def end_display(self):
        self.request_agent("Cancel", None, lambda _reply: self.pair_success())

    def request_second(self):
        """BlueZ asks again while the first request is held."""
        self.bus.call(self.agent_owner, self.agent, AGENT, *CONSENT["authorize"], None,
                      Gio.DBusCallFlags.NONE, 8000, None, self.second_response, None)

    def second_response(self, bus, result, _data):
        try:
            bus.call_finish(result)
        except GLib.Error as error:
            refused = Gio.DBusError.get_remote_error(error) == ERROR + "Rejected"
        else:
            refused = False
        went_on = not self.connecting and ("Connect" in self.trail or ("Trusted" in self.trail and not self.trusting))
        if not refused or len(self.prompts) != 1 or self.agent_errors or went_on:
            self.error = "The second request disturbed the first"
            self.loop.quit()
            return
        self.act(self.prompts[0]["id"])

    def act(self, prompt_id):
        self.answered = True
        if self.action in ("accept", "reject"):
            self.answer(prompt_id, self.action == "accept")
        elif self.action == "signal":
            self.child.send_signal(signal.SIGTERM)
        elif self.action == "eof":
            self.child.stdin.close()
        elif self.action == "revoke":
            self.bus.call(self.agent_owner, self.agent, AGENT, "Cancel", None, None,
                          Gio.DBusCallFlags.NONE, 8000, None, None, None)

    def write_line(self, line):
        self.child.stdin.write(line + b"\n")
        self.child.stdin.flush()

    def answer(self, prompt_id, accept, value=None):
        self.answered = True
        self.write_line(json.dumps({"id": prompt_id, "accept": accept, "value": value}).encode())

    def confirmed(self, reply):
        assert reply == (), reply
        if self.case in ("retry", "retry-pair"):
            self.pair_success()
        else:
            self.request_agent("RequestPinCode", GLib.Variant("(o)", (DEVICE_PATH,)), self.pin_entered)

    def pin_entered(self, reply):
        assert reply == ("0123",), reply
        self.request_agent("RequestPasskey", GLib.Variant("(o)", (DEVICE_PATH,)), self.passkey_entered)

    def passkey_entered(self, reply):
        assert reply == (456789,), reply
        if self.case == "qml":
            self.display_passkey(0)
        else:
            self.pair_success()

    def pair_success(self):
        self.update("Paired", True)
        self.update("Bonded", True)
        self.finish_discovery()

    def report_bond(self):
        self.update("Bonded", True)
        # Complete discovery after the original two-second authentication deadline.
        GLib.timeout_add(1400, self.finish_discovery)
        return GLib.SOURCE_REMOVE

    def finish_discovery(self):
        if self.pair_request:
            if not self.properties["Paired"].unpack():
                self.update("Paired", True)
            self.update("ServicesResolved", True)
            self.pair_request.return_value(None)
            self.pair_request = None
        return GLib.SOURCE_REMOVE

    def read_output(self, _fd, _condition):
        chunk = os.read(self.child.stdout.fileno(), 4096)
        if not chunk:
            return GLib.SOURCE_REMOVE
        seen = self.received.count(b"\n")
        self.received += chunk
        for line in self.received.split(b"\n")[seen:-1]:
            if line == b"BLUEZ_QML: DISPLAYED" or line.endswith(b" BLUEZ_QML: DISPLAYED"):
                self.end_display()
            elif line.startswith(b"PROMPT "):
                self.prompts.append(json.loads(line.split(b" ", 1)[1]))
                self.prompted(self.prompts[-1])
        return GLib.SOURCE_CONTINUE

    def prompted(self, prompt):
        if self.consent:
            for line in UNUSABLE_ANSWERS:
                self.write_line(line)
            if self.early:
                self.pair_success()
            if self.stage == "unclaimed":
                self.update("Trusted", False)
            if self.trust_reply:
                self.trust_reply.return_value(None)
            if self.stage == "retrusted":
                self.update("Trusted", False)
            if self.stage in ("retrusted", "unclaimed"):
                self.update("Trusted", True)
            if self.stage in ("connected", "dropped"):
                self.set_connected()
                self.connect_reply.return_value(None)
                self.connect_reply = None
            if self.stage == "dropped":
                self.update("Connected", False)
            self.request_second()
        elif prompt["kind"] == "pin" and self.case == "cancel":
            self.child.send_signal(signal.SIGTERM)
        elif prompt["kind"] == "pin" and self.case == "closed-pin":
            self.child.stdin.close()
        elif prompt["kind"] == "pin" and self.case == "invalid-pin":
            self.answer(prompt["id"], True, "9" * 17)
        elif prompt["kind"] != "display":
            self.answer(prompt["id"], True, {"pin": "0123", "passkey": "456789"}.get(prompt["kind"]))

    def child_exited(self, _fd, _condition):
        self.exited = True
        self.finish_if_settled()
        return GLib.SOURCE_REMOVE

    def finish_if_settled(self):
        if self.exited and not self.pair_request:
            if not self.expected_error or self.agent_errors:
                self.loop.quit()

    def watchdog(self):
        self.error = "Pairing subprocess did not finish"
        self.loop.quit()
        return GLib.SOURCE_REMOVE

    def run(self, env, stderr, fixture=None):
        command = [sys.executable, "-B", str(HELPER), ADDRESS, "30", "2", "0.05"]
        if self.case == "same-address":
            command.append(DEVICE_PATH)
        if self.case in ("timeout", "timely-bond") or self.action == "timeout":
            command = [sys.executable, "-B", __file__, "--short-deadline"]
        elif fixture is not None:
            command = ["qs", "-p", str(fixture), "--no-color"]
        self.child = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr)
        with_fd = os.pidfd_open(self.child.pid)
        conditions = GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR
        sources = [GLib.io_add_watch(self.child.stdout.fileno(), GLib.PRIORITY_DEFAULT, conditions, self.read_output),
                   GLib.io_add_watch(with_fd, GLib.PRIORITY_DEFAULT, conditions, self.child_exited),
                   GLib.timeout_add_seconds(30 if fixture else 8, self.watchdog)]
        try:
            self.loop.run()
            if self.error:
                self.child.kill()
            remainder, _ = self.child.communicate(timeout=3) if not self.child.stdin.closed else (self.child.stdout.read(), None)
            self.received += remainder
            rc = self.child.wait(timeout=3)
            return rc, self.received.decode(errors="replace")
        finally:
            for source in sources:
                if self.loop.get_context().find_source_by_id(source):
                    GLib.source_remove(source)
            os.close(with_fd)
            self.bus.signal_unsubscribe(self.owner_watch)
            for registration in self.objects:
                self.bus.unregister_object(registration)


PROFILE = ("r", "home", "config", "cache", "data", "state")


def check_logs(name, stdout, stderr, profile):
    """Only the helper's own PROMPT lines may carry a code."""
    logged = [line for line in stdout.splitlines() if not line.startswith("PROMPT ")] + [stderr]
    if name.startswith("qml"):
        shell_logs = [path for folder in PROFILE for path in (profile / folder).rglob("*log*")
                      if path.is_file() and not path.is_symlink()]
        assert shell_logs, f"{name}: found no shell log to check"
        logged += [path.read_bytes().decode("latin-1") for path in shell_logs]
    for code in CODES:
        assert not any(code in text for text in logged), f"{name}: a pairing code reached a log"
    for typed in ("0123", "456789"):
        assert typed not in stdout, f"{name}: the helper repeated the typed code"


def consent_cases():
    for kind, (method, _) in CONSENT.items():
        for action, error in ACTIONS.items():
            start = ["RegisterAgent", "Pair", method]
            if error:
                yield f"{action}-{kind}", 1, start + ["UnregisterAgent", "PairOwnerLost"]
            else:
                yield f"{action}-{kind}", 0, start + ["Trusted", "Connect", "UnregisterAgent"]
    start = ["RegisterAgent", "Pair", "AuthorizeService"]
    yield "early-accept-service", 0, start + ["Trusted", "Connect", "UnregisterAgent"]
    yield "early-reject-service", 1, start + ["UnregisterAgent"]
    start = ["RegisterAgent", "Pair", "Trusted", "AuthorizeService"]
    yield "trusting-accept-service", 0, start + ["Connect", "UnregisterAgent"]
    for action in ("reject", "eof", "timeout"):
        yield f"trusting-{action}-service", 1, start + ["Untrusted", "UnregisterAgent"]
    for stage in ("retrusted", "unclaimed"):
        yield f"{stage}-reject-service", 1, start + ["UnregisterAgent"]
    start = ["RegisterAgent", "Pair", "Trusted", "Connect", "AuthorizeService"]
    yield "connected-accept-service", 0, start + ["UnregisterAgent"]
    for action in ("reject", "eof", "timeout", "signal", "revoke"):
        yield f"connected-{action}-service", 1, start + ["Untrusted", "Disconnect", "UnregisterAgent"]
    yield "dropped-accept-service", 0, start + ["Connect", "UnregisterAgent"]
    yield "connecting-reject-service", 1, start + ["Untrusted", "Disconnect", "UnregisterAgent"]
    start = ["RegisterAgent", "Pair", "AuthorizeService"]
    yield "linked-reject-service", 1, start + ["Disconnect", "UnregisterAgent"]
    yield "joined-reject-service", 1, start + ["UnregisterAgent", "PairOwnerLost"]


def check_prompts(service, stdout):
    """The helper's own output, where the case reads it directly."""
    lines = stdout.splitlines()
    prompts = [json.loads(line.split(" ", 1)[1]) for line in lines if line.startswith("PROMPT ")]
    cleared = [int(line.split()[1]) for line in lines if line.startswith("PROMPT_CLEARED ")]
    if service.consent:
        method, _ = CONSENT[service.consent]
        code = {"code": "100200"} if service.consent == "confirm" else {}
        uuid = {"service": "0000110b-0000-1000-8000-00805f9b34fb"} if service.consent == "service" else {}
        assert prompts == [{"id": 1, "kind": service.consent, **code, **uuid}], prompts
        assert cleared == [1], cleared
        error = service.expected_error
        assert service.agent_errors == ([(method, ERROR + error)] if error else []), service.agent_errors
    elif service.case == "display":
        progress = [{"id": 2, "kind": "display", "code": "271828", "entered": entered} for entered in range(3)]
        assert prompts == [{"id": 1, "kind": "display", "code": "31415"}, *progress], prompts
        assert cleared == [1, 2], cleared
    elif service.case in ("success", "late-device", "same-address", "default-denied"):
        assert [prompt["kind"] for prompt in prompts] == ["confirm", "pin", "passkey"], prompts
        assert cleared == [1, 2, 3], cleared
    elif service.case in ("closed-pin", "cancel", "invalid-pin"):
        assert service.agent_errors == [("RequestPinCode", ERROR + service.expected_error)], service.agent_errors
    elif service.case == "qml-enter":
        assert service.agent_errors == [("RequestConfirmation", ERROR + "Rejected")], service.agent_errors


def qml_fixture(work):
    shell = work / "source"
    shutil.copytree(SOURCE, shell, copy_function=link_or_copy,
                    ignore=shutil.ignore_patterns(".git", ".qmlls.ini", ".envrc", "__pycache__"))
    fixture = shell / "bluetooth-pairing-test.qml"
    shutil.copyfile(shell / "Scripts/dev/fixtures/BluetoothPairingRegression.qml", fixture)
    units = (shell / "Scripts/dev/fixtures/BluetoothPairingUnits.qml").read_text()
    (shell / "bluetooth-pairing-units.qml").write_text(units.replace('"../../../Helpers/', '"./Helpers/'))
    shutil.copyfile(shell / "Scripts/dev/fixtures/BluetoothPairingOverlay.qml", shell / "bluetooth-pairing-overlay.qml")
    for name in PROFILE:
        (work / name).mkdir(mode=0o700)
    wayland = Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ["WAYLAND_DISPLAY"]
    return fixture, {"XDG_RUNTIME_DIR": str(work / "r"), "WAYLAND_DISPLAY": str(wayland),
                     "QT_QPA_PLATFORM": "wayland", "ATMOSPHERA_DEBUG": "1", "HOME": str(work / "home"),
                     "XDG_CONFIG_HOME": str(work / "config"), "XDG_CACHE_HOME": str(work / "cache"),
                     "XDG_DATA_HOME": str(work / "data"), "XDG_STATE_HOME": str(work / "state")}


def run_fixture(shell, name, env):
    result = subprocess.run(["qs", "-p", str(shell / f"bluetooth-pairing-{name}.qml"), "--no-color"], env=env,
                            capture_output=True, text=True, timeout=60)
    assert f"BLUETOOTH_PAIRING_{name.upper()}: PASS" in result.stdout, result.stdout + result.stderr
    print(f"Bluetooth pairing {name}: PASS", flush=True)


def run_cases(selected):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    reply = bus.call_sync(DBUS, "/org/freedesktop/DBus", DBUS, "RequestName",
                          GLib.Variant("(su)", ("org.bluez", 4)), None, Gio.DBusCallFlags.NONE, 2000, None)
    assert reply.unpack() == (1,), reply
    with tempfile.TemporaryDirectory(prefix="bt-") as work:
        directory = Path(work)
        tripwire = directory / "bluetoothctl"
        tripwire.write_text('#!/bin/sh\ntouch "$BLUETOOTH_TEST_TRIPWIRE"\nexit 127\n')
        tripwire.chmod(0o755)
        env = dict(os.environ, DBUS_SYSTEM_BUS_ADDRESS=os.environ["DBUS_SESSION_BUS_ADDRESS"],
                   PATH=f"{work}:{os.environ['PATH']}", BLUETOOTH_TEST_TRIPWIRE=str(directory / "legacy-spawn"))
        normal = ["RegisterAgent", "Pair", "RequestConfirmation", "RequestPinCode", "RequestPasskey",
                  "Trusted", "Connect", "UnregisterAgent"]
        short = ["RegisterAgent", "Pair", "RequestConfirmation"]
        cases = [
            ("success", 0, normal),
            ("late-device", 0, normal),
            ("same-address", 0, normal),
            ("default-denied", 0, normal),
            ("retry", 0, short + ["Trusted", "Connect", "Connect", "UnregisterAgent"]),
            ("timely-bond", 0, ["RegisterAgent", "Pair", "Trusted", "Connect", "UnregisterAgent"]),
            ("retry-pair", 0, ["RegisterAgent", "Pair", "Pair", "RequestConfirmation", "Trusted", "Connect", "UnregisterAgent"]),
            ("timeout", 1, ["RegisterAgent", "Pair", "UnregisterAgent", "PairOwnerLost"]),
            ("closed-pin", 1, short + ["RequestPinCode", "UnregisterAgent", "PairOwnerLost"]),
            ("cancel", 1, short + ["RequestPinCode", "UnregisterAgent", "PairOwnerLost"]),
            ("invalid-pin", 1, short + ["RequestPinCode", "UnregisterAgent", "PairOwnerLost"]),
            ("display", 0, ["RegisterAgent", "Pair", "DisplayPinCode"] + ["DisplayPasskey"] * 3
             + ["Cancel", "Trusted", "Connect", "UnregisterAgent"]),
            *consent_cases(),
            ("qml", 0, normal[:5] + ["DisplayPasskey"] * 3 + ["Cancel"] + normal[5:]),
            ("qml-enter", 0, short + ["UnregisterAgent", "PairOwnerLost"]),
        ]
        unknown = set(selected) - {case[0] for case in cases}
        assert not unknown, f"Unknown cases: {sorted(unknown)}"
        cases = [case for case in cases if not selected or case[0] in selected]
        fixture = profile = None
        if any(case[0].startswith("qml") for case in cases):
            fixture, profile = qml_fixture(directory)
            for name in ("units", "overlay"):
                run_fixture(fixture.parent, name, dict(env, **profile))
        for name, status, trail in cases:
            service = MockBlueZ(bus, name)
            with tempfile.TemporaryFile(dir=work) as errors:
                if name.startswith("qml"):
                    rc, stdout = service.run(dict(env, BLUEZ_QML_CASE=name, **profile), errors, fixture)
                else:
                    rc, stdout = service.run(env, errors)
                errors.seek(0)
                stderr = errors.read().decode(errors="replace")
            assert not (directory / "legacy-spawn").exists(), f"{name}: spawned bluetoothctl"
            assert rc == status and trail == service.trail and not service.error, (
                name, rc, service.trail, stdout, stderr, service.error)
            assert service.default_agents == [OTHER_AGENT], (name, service.default_agents)
            check_logs(name, stdout, stderr, directory)
            check_prompts(service, stdout)
            if name.startswith("qml"):
                assert "BLUEZ_QML: PASS" in stdout, stdout + stderr
            if name == "timeout":
                assert "Failed to pair within timeout." in stdout, stdout
            print(f"BlueZ {name}: PASS", flush=True)


def main():
    if sys.argv[1:] == ["--short-deadline"]:
        helper = load_helper()
        bus = helper.open_system_bus()
        return helper.Pairing(bus, ADDRESS, 2.0, 1, 0, sys.stdin.fileno()).run()
    if sys.argv[1:2] == ["--private-bus"]:
        run_cases(sys.argv[2:])
        check_units()
        return 0
    with tempfile.TemporaryDirectory(prefix="bus-") as runtime:
        command = private_session(Path(runtime), [sys.executable, "-B", __file__, "--private-bus", *sys.argv[1:]])
        return subprocess.run(command, timeout=180).returncode


if __name__ == "__main__":
    sys.exit(main())
