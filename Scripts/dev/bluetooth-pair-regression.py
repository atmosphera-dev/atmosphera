#!/usr/bin/env python3
"""Drive the pairing CLI against an isolated, event-driven BlueZ service."""

import importlib.util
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
BLUEZ_XML = """
<node>
  <interface name="org.freedesktop.DBus.ObjectManager">
    <method name="GetManagedObjects"><arg type="a{oa{sa{sv}}}" direction="out"/></method>
    <signal name="InterfacesAdded"><arg type="o"/><arg type="a{sa{sv}}"/></signal>
  </interface>
  <interface name="org.bluez.AgentManager1">
    <method name="RegisterAgent"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
    <method name="UnregisterAgent"><arg type="o" direction="in"/></method>
  </interface>
  <interface name="org.bluez.Device1">
    <method name="Pair"/><method name="CancelPairing"/><method name="Connect"/>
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
    assert helper.parse_args([ADDRESS.lower(), "30", "4", "1.5"]) == (ADDRESS, 30, 4, 1.5)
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
    devices = {
        "/first": {DEVICE: {"Address": ADDRESS, "Adapter": "/hci0"}},
        "/second": {DEVICE: {"Address": ADDRESS, "Adapter": "/hci1"}},
        "/hci1": {helper.ADAPTER: {"Powered": True}},
    }
    assert helper.find_device(devices, ADDRESS)[0] == "/second"
    assert helper.find_device(devices, "00:00:00:00:00:00") is None


class MockBlueZ:
    def __init__(self, bus, case):
        self.bus = bus
        self.case = case
        self.loop = GLib.MainLoop()
        self.agent = None
        self.agent_owner = None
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
            invocation.return_value(GLib.Variant("(a{oa{sa{sv}}})", (objects,)))
        elif method == "RegisterAgent":
            self.trail.append(method)
            self.agent_owner, self.agent = sender, args[0]
            assert args[1] == "KeyboardDisplay", args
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
            elif self.case != "timeout":
                self.request_agent("RequestConfirmation", GLib.Variant("(ou)", (DEVICE_PATH, 100200)),
                                   self.confirmed)
        elif method == "CancelPairing":
            self.trail.append(method)
            invocation.return_value(None)
        elif method == "Set":
            self.trail.append("Trusted")
            assert args == (DEVICE, "Trusted", True), args
            assert self.properties["Paired"].unpack(), self.trail
            self.properties["Trusted"] = GLib.Variant("b", True)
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
            else:
                if self.case != "late-device":
                    self.set_connected()
                invocation.return_value(None)
        elif method == "UnregisterAgent":
            self.trail.append(method)
            assert args == (self.agent,), args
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
        self.bus.call(self.agent_owner, self.agent, "org.bluez.Agent1", method, value, None,
                      Gio.DBusCallFlags.NONE, 4000, None, self.agent_response, (method, callback))

    def agent_response(self, bus, result, request):
        method, callback = request
        try:
            reply = bus.call_finish(result).unpack()
        except GLib.Error as error:
            self.agent_errors.append((method, Gio.DBusError.get_remote_error(error)))
            if self.case not in ("cancel", "closed-pin"):
                self.error = str(error)
            self.finish_if_settled()
            return
        try:
            callback(reply)
        except AssertionError as error:
            self.error = str(error)
            self.loop.quit()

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
        new_output = self.received.count(b"PIN_REQUIRED")
        self.received += chunk
        if self.case == "qml":
            return GLib.SOURCE_CONTINUE
        while new_output < self.received.count(b"PIN_REQUIRED"):
            new_output += 1
            if self.case == "cancel":
                self.child.send_signal(signal.SIGTERM)
            elif self.case == "closed-pin":
                self.child.stdin.close()
            else:
                self.child.stdin.write(b"0123\n" if new_output == 1 else b"456789\n")
                self.child.stdin.flush()
        return GLib.SOURCE_CONTINUE

    def child_exited(self, _fd, _condition):
        self.exited = True
        self.finish_if_settled()
        return GLib.SOURCE_REMOVE

    def finish_if_settled(self):
        if self.exited and not self.pair_request:
            if self.case not in ("cancel", "closed-pin") or self.agent_errors:
                self.loop.quit()

    def watchdog(self):
        self.error = "Pairing subprocess did not finish"
        self.loop.quit()
        return GLib.SOURCE_REMOVE

    def run(self, env, fixture=None):
        command = [sys.executable, "-B", str(HELPER), ADDRESS, "30", "2", "0.05"]
        if self.case in ("timeout", "timely-bond"):
            command = [sys.executable, "-B", __file__, "--short-deadline"]
        elif fixture is not None:
            command = ["qs", "-p", str(fixture), "--no-color"]
        self.child = subprocess.Popen(command, env=env, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        with_fd = os.pidfd_open(self.child.pid)
        conditions = GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR
        sources = [GLib.io_add_watch(self.child.stdout.fileno(), GLib.PRIORITY_DEFAULT, conditions, self.read_output),
                   GLib.io_add_watch(with_fd, GLib.PRIORITY_DEFAULT, conditions, self.child_exited),
                   GLib.timeout_add_seconds(8, self.watchdog)]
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


def qml_fixture(work):
    shell = work / "source"
    shutil.copytree(SOURCE, shell, copy_function=link_or_copy,
                    ignore=shutil.ignore_patterns(".git", ".qmlls.ini", ".envrc", "__pycache__"))
    fixture = shell / "bluetooth-pairing-test.qml"
    shutil.copyfile(shell / "Scripts/dev/fixtures/BluetoothPairingRegression.qml", fixture)
    for name in ("r", "home", "config", "cache", "data", "state"):
        (work / name).mkdir(mode=0o700)
    wayland = Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ["WAYLAND_DISPLAY"]
    return fixture, {"XDG_RUNTIME_DIR": str(work / "r"), "WAYLAND_DISPLAY": str(wayland),
                     "QT_QPA_PLATFORM": "wayland", "HOME": str(work / "home"),
                     "XDG_CONFIG_HOME": str(work / "config"), "XDG_CACHE_HOME": str(work / "cache"),
                     "XDG_DATA_HOME": str(work / "data"), "XDG_STATE_HOME": str(work / "state")}


def run_cases():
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
            ("retry", 0, short + ["Trusted", "Connect", "Connect", "UnregisterAgent"]),
            ("timely-bond", 0, ["RegisterAgent", "Pair", "Trusted", "Connect", "UnregisterAgent"]),
            ("retry-pair", 0, ["RegisterAgent", "Pair", "Pair", "RequestConfirmation", "Trusted", "Connect", "UnregisterAgent"]),
            ("timeout", 1, ["RegisterAgent", "Pair", "UnregisterAgent", "PairOwnerLost"]),
            ("closed-pin", 1, short + ["RequestPinCode", "UnregisterAgent", "PairOwnerLost"]),
            ("cancel", 1, short + ["RequestPinCode", "UnregisterAgent", "PairOwnerLost"]),
            ("qml", 0, normal),
        ]
        for name, status, trail in cases:
            service = MockBlueZ(bus, name)
            if name == "qml":
                fixture, profile = qml_fixture(directory)
                rc, stdout = service.run(dict(env, **profile), fixture)
                assert "BLUEZ_QML: PASS" in stdout, stdout
            else:
                rc, stdout = service.run(env)
            assert not (directory / "legacy-spawn").exists(), f"{name}: spawned bluetoothctl"
            assert rc == status and trail == service.trail and not service.error, (name, rc, service.trail, stdout, service.error)
            assert "0123" not in stdout and "456789" not in stdout, stdout
            if name in ("success", "late-device"):
                assert stdout.count("[pair] PIN_REQUIRED\n") == 2, stdout
            if name == "timeout":
                assert "Failed to pair within timeout." in stdout, stdout
            if name in ("closed-pin", "cancel"):
                assert service.agent_errors == [("RequestPinCode", "org.bluez.Error.Canceled")], service.agent_errors
            print(f"BlueZ {name}: PASS", flush=True)


def main():
    if sys.argv[1:] == ["--short-deadline"]:
        helper = load_helper()
        bus = helper.open_system_bus()
        return helper.Pairing(bus, ADDRESS, 2.0, 1, 0, sys.stdin.fileno()).run()
    if sys.argv[1:] == ["--private-bus"]:
        run_cases()
        check_units()
        return 0
    with tempfile.TemporaryDirectory(prefix="bus-") as runtime:
        command = private_session(Path(runtime), [sys.executable, "-B", __file__, "--private-bus"])
        return subprocess.run(command, timeout=90).returncode


if __name__ == "__main__":
    sys.exit(main())
