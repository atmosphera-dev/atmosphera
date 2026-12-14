#!/usr/bin/env python3
"""Pair one selected device with BlueZ using Atmosphera's line protocol."""

import math
import os
import signal
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

try:
    gi.require_version("GLibUnix", "2.0")
    from gi.repository import GLibUnix
    add_unix_signal = GLibUnix.signal_add
except (ImportError, ValueError):
    add_unix_signal = GLib.unix_signal_add


BLUEZ = "org.bluez"
DEVICE = BLUEZ + ".Device1"
ADAPTER = BLUEZ + ".Adapter1"
AGENT = BLUEZ + ".Agent1"
MANAGER = BLUEZ + ".AgentManager1"
AGENT_PATH = "/app/atmosphera/PairingAgent"
DBUS = "org.freedesktop.DBus"
PROPERTIES = DBUS + ".Properties"
OBJECTS = DBUS + ".ObjectManager"
CALL_TIMEOUT = 5000
# GDBus reserves the largest signed millisecond timeout for caller-owned deadlines.
DBUS_NO_TIMEOUT = (1 << 31) - 1
AGENT_XML = """
<node><interface name="org.bluez.Agent1">
  <method name="Release"/>
  <method name="RequestPinCode"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
  <method name="DisplayPinCode"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
  <method name="RequestPasskey"><arg type="o" direction="in"/><arg type="u" direction="out"/></method>
  <method name="DisplayPasskey"><arg type="o" direction="in"/><arg type="u" direction="in"/><arg type="q" direction="in"/></method>
  <method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
  <method name="RequestAuthorization"><arg type="o" direction="in"/></method>
  <method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
  <method name="Cancel"/>
</interface></node>
"""


def log(message):
    print(f"[pair] {message}", flush=True)


def parse_args(argv):
    if len(argv) < 4:
        raise ValueError("Usage: bluetooth-pair.py <addr> <pairWaitSeconds> <attempts> <intervalSec>")
    address = argv[0]
    if len(address) < 17:
        raise ValueError(f"Invalid Bluetooth address: '{address}'")
    wait, attempts, interval = float(argv[1]), int(argv[2]), float(argv[3])
    if (not math.isfinite(wait) or wait >= DBUS_NO_TIMEOUT / 1000
            or not 0 <= interval < (DBUS_NO_TIMEOUT - CALL_TIMEOUT) / 1000):
        raise ValueError("Invalid Bluetooth pairing timeout or retry interval.")
    if wait < 30:
        log(f"Warning: pairWaitSeconds ({wait}s) is too short. Enforcing 45s minimum.")
        wait = 45
    return address.upper(), wait, attempts, interval


def find_device(objects, address):
    matching = [(path, interfaces[DEVICE]) for path, interfaces in objects.items()
                if interfaces.get(DEVICE, {}).get("Address", "").upper() == address]
    if not matching:
        return None

    def priority(match):
        path, props = match
        powered = objects.get(props.get("Adapter"), {}).get(ADAPTER, {}).get("Powered", False)
        return not powered, path

    return min(matching, key=priority)


def pin_reply(method, pin):
    if method == "RequestPasskey":
        if pin.isascii() and pin.isdecimal() and len(pin) <= 6:
            return GLib.Variant("(u)", (int(pin),))
        raise ValueError("Bluetooth passkey must contain up to six digits.")
    if 1 <= len(pin) <= 16 and pin.isprintable():
        return GLib.Variant("(s)", (pin,))
    raise ValueError("Invalid Bluetooth PIN.")


def open_system_bus():
    address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SYSTEM, None)
    flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    return Gio.DBusConnection.new_for_address_sync(address, flags, None, None)


class Pairing:
    def __init__(self, bus, address, wait, attempts, interval, input_fd):
        self.bus = bus
        self.address = address
        self.wait_ms = math.ceil(wait * 1000)
        self.attempts = attempts
        self.interval_ms = math.ceil(interval * 1000)
        self.input_fd = input_fd
        self.loop = GLib.MainLoop()
        self.cancellable = Gio.Cancellable()
        self.owner = ""
        self.device = None
        self.props = {}
        self.objects = {}
        self.phase = "discovering"
        self.agent_id = 0
        self.deadline_id = 0
        self.retry_id = 0
        self.check_id = 0
        self.stdin_id = 0
        self.signal_ids = []
        self.subscriptions = []
        self.registered = False
        self.pin_request = None
        self.pin_buffer = b""
        self.result = 1

    def call_sync(self, path, interface, method, args=None, destination=None):
        return self.bus.call_sync(destination or self.owner, path, interface, method, args,
                                  None, Gio.DBusCallFlags.NONE, CALL_TIMEOUT, None)

    def call(self, path, interface, method, args, complete, deadline=CALL_TIMEOUT):
        self.bus.call(self.owner, path, interface, method, args, None, Gio.DBusCallFlags.NONE,
                      deadline, self.cancellable, self.call_done, complete)

    def call_done(self, bus, result, complete):
        try:
            reply = bus.call_finish(result)
        except GLib.Error as error:
            if self.phase != "done":
                complete(None, error)
        else:
            if self.phase != "done":
                complete(reply, None)

    def subscribe(self, sender, interface, member, path, arg, callback):
        self.subscriptions.append(self.bus.signal_subscribe(
            sender, interface, member, path, arg, Gio.DBusSignalFlags.NONE, callback))

    def run(self):
        try:
            self.owner = self.call_sync("/org/freedesktop/DBus", DBUS, "GetNameOwner",
                                       GLib.Variant("(s)", (BLUEZ,)), DBUS).unpack()[0]
            self.subscribe(DBUS, DBUS, "NameOwnerChanged", "/org/freedesktop/DBus", BLUEZ, self.owner_changed)
            self.subscribe(self.owner, OBJECTS, "InterfacesAdded", None, None, self.interfaces_added)
            self.subscribe(self.owner, OBJECTS, "InterfacesRemoved", None, None, self.interfaces_removed)
            self.subscribe(self.owner, PROPERTIES, "PropertiesChanged", None, DEVICE, self.properties_changed)
            self.objects = self.call_sync("/", OBJECTS, "GetManagedObjects").unpack()[0]
            self.signal_ids = [add_unix_signal(GLib.PRIORITY_DEFAULT, signum, self.interrupted)
                               for signum in (signal.SIGINT, signal.SIGTERM)]
            self.deadline_id = GLib.timeout_add(self.wait_ms, self.pair_timeout)
            self.select_device()
            self.loop.run()
        except GLib.Error as error:
            log(error.message)
        finally:
            self.close()
        return self.result

    def select_device(self):
        if self.phase != "discovering":
            return
        match = find_device(self.objects, self.address)
        if match is None:
            return
        self.device, self.props = match
        self.phase = "registering"
        interface = Gio.DBusNodeInfo.new_for_xml(AGENT_XML).interfaces[0]
        self.agent_id = self.bus.register_object(AGENT_PATH, interface, self.agent_method, None, None)
        log(f"Attempting to pair with {self.address}...")
        self.call("/org/bluez", MANAGER, "RegisterAgent",
                  GLib.Variant("(os)", (AGENT_PATH, "KeyboardDisplay")), self.agent_registered)

    def interfaces_added(self, _bus, _sender, _path, _interface, _signal, params):
        path, interfaces = params.unpack()
        self.objects.setdefault(path, {}).update(interfaces)
        self.select_device()

    def interfaces_removed(self, _bus, _sender, _path, _interface, _signal, params):
        path, interfaces = params.unpack()
        for interface in interfaces:
            self.objects.get(path, {}).pop(interface, None)
        if path == self.device and DEVICE in interfaces:
            self.finish("Bluetooth device disappeared.")

    def owner_changed(self, _bus, _sender, _path, _interface, _signal, params):
        _, old, _ = params.unpack()
        if old == self.owner:
            self.finish("BlueZ disconnected.")

    def properties_changed(self, _bus, _sender, path, _interface, _signal, params):
        if path != self.device or self.phase == "done":
            return
        _, changed, invalidated = params.unpack()
        self.props.update(changed)
        for key in invalidated:
            self.props.pop(key, None)
        self.observe_state()
        if self.phase != "done" and {"Paired", "Bonded", "Connected", "ServicesResolved"}.intersection(invalidated):
            self.call(self.device, PROPERTIES, "GetAll", GLib.Variant("(s)", (DEVICE,)), self.state_received)

    def observe_state(self):
        if self.phase == "pairing" and self.paired():
            self.wait_for_services("resolving-pair")
        elif self.phase == "waiting-for-pair" and self.paired():
            self.stop_timer("retry_id")
            if self.props.get("ServicesResolved"):
                self.trust_device()
            else:
                self.wait_for_services("resolving-other")
        elif self.phase == "resolving-other" and self.props.get("ServicesResolved"):
            self.trust_device()
        elif self.phase in ("checking-connect", "retrying") and self.props.get("Connected"):
            self.finish("Connected successfully, we are done here.", 0)

    def state_received(self, reply, error):
        if not error:
            self.props.update(reply.unpack()[0])
            self.observe_state()

    def paired(self):
        return self.props.get("Paired") or self.props.get("Bonded")

    def wait_for_services(self, phase):
        self.phase = phase
        self.stop_timer("deadline_id")
        self.deadline_id = GLib.timeout_add(self.wait_ms, self.pair_timeout)

    def agent_registered(self, _reply, error):
        if error:
            self.finish(f"Could not register pairing agent: {error.message}")
            return
        self.registered = True
        if self.paired():
            self.trust_device()
            return
        self.begin_pair()

    def begin_pair(self):
        self.retry_id = 0
        self.phase = "pairing"
        self.call(self.device, DEVICE, "Pair", None, self.pair_finished, DBUS_NO_TIMEOUT)
        return GLib.SOURCE_REMOVE

    def pair_finished(self, _reply, error):
        remote_error = Gio.DBusError.get_remote_error(error) if error else None
        if remote_error == BLUEZ + ".Error.InProgress":
            self.phase = "waiting-for-pair"
            self.observe_state()
            if self.phase == "waiting-for-pair":
                self.retry_id = GLib.timeout_add(self.interval_ms or CALL_TIMEOUT, self.begin_pair)
            return
        if not error or self.paired() or remote_error == BLUEZ + ".Error.AlreadyExists":
            self.trust_device()
        else:
            self.finish(f"Failed to pair: {error.message}")

    def trust_device(self):
        self.phase = "trusting"
        self.stop_timer("deadline_id")
        self.stop_timer("retry_id")
        log("Device is paired. Trusting...")
        self.call(self.device, PROPERTIES, "Set",
                  GLib.Variant("(ssv)", (DEVICE, "Trusted", GLib.Variant("b", True))), self.trusted)

    def trusted(self, _reply, error):
        if error:
            self.finish(f"Could not trust device: {error.message}")
        else:
            log("Connecting...")
            self.connect_device()

    def connect_device(self):
        self.retry_id = 0
        if self.attempts <= 0:
            self.finish("Failed to connect after all attempts.")
            return GLib.SOURCE_REMOVE
        self.attempts -= 1
        self.phase = "connecting"
        self.call(self.device, DEVICE, "Connect", None, self.connect_finished, CALL_TIMEOUT + self.interval_ms)
        return GLib.SOURCE_REMOVE

    def connect_finished(self, _reply, error):
        remote_error = Gio.DBusError.get_remote_error(error) if error else None
        if self.props.get("Connected") or remote_error == BLUEZ + ".Error.AlreadyConnected":
            self.finish("Connected successfully, we are done here.", 0)
            return
        self.phase = "checking-connect"
        if not error or remote_error == BLUEZ + ".Error.InProgress":
            self.check_id = GLib.timeout_add(CALL_TIMEOUT, self.connect_check_timeout)
        self.call(self.device, PROPERTIES, "GetAll", GLib.Variant("(s)", (DEVICE,)), self.connect_checked)

    def connect_checked(self, reply, error):
        self.state_received(reply, error)
        if self.phase == "checking-connect" and not self.check_id:
            self.retry_connect()

    def connect_check_timeout(self):
        self.check_id = 0
        self.retry_connect()
        return GLib.SOURCE_REMOVE

    def retry_connect(self):
        if self.attempts <= 0:
            self.finish("Failed to connect after all attempts.")
        else:
            log("Connection attempt failed. Retrying...")
            self.phase = "retrying"
            self.retry_id = GLib.timeout_add(self.interval_ms, self.connect_device)

    def agent_method(self, _bus, sender, _path, _interface, method, parameters, invocation):
        args = parameters.unpack()
        if sender != self.owner or (args and args[0] != self.device) or self.phase == "done":
            invocation.return_dbus_error(BLUEZ + ".Error.Rejected", "This pairing request is not owned by Atmosphera.")
            return
        if method in ("RequestPinCode", "RequestPasskey"):
            self.request_pin(method, invocation)
            return
        invocation.return_value(None)
        if method == "Cancel":
            self.finish("BlueZ cancelled pairing.")
        elif method == "Release":
            self.registered = False
            self.finish("BlueZ released the pairing agent.")
        elif method == "DisplayPinCode":
            log(f"Enter PIN {args[1]} on the Bluetooth device.")
        elif method == "DisplayPasskey":
            log(f"Enter passkey {args[1]:06d} on the Bluetooth device.")

    def request_pin(self, method, invocation):
        if self.pin_request:
            invocation.return_dbus_error(BLUEZ + ".Error.Rejected", "Another PIN request is already pending.")
            return
        self.pin_request = method, invocation
        self.pin_buffer = b""
        self.stdin_id = GLib.io_add_watch(self.input_fd, GLib.PRIORITY_DEFAULT,
                                          GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.read_pin)
        log("PIN_REQUIRED")

    def read_pin(self, _channel, _condition):
        chunk = os.read(self.input_fd, 256)
        self.pin_buffer += chunk
        if chunk and b"\n" not in self.pin_buffer and len(self.pin_buffer) <= 128:
            return GLib.SOURCE_CONTINUE
        self.stdin_id = 0
        method, invocation = self.pin_request
        self.pin_request = None
        if not chunk:
            invocation.return_dbus_error(BLUEZ + ".Error.Canceled", "PIN input closed.")
            self.finish("Pairing cancelled while waiting for input.")
            return GLib.SOURCE_REMOVE
        try:
            pin = self.pin_buffer.split(b"\n", 1)[0].decode().strip()
            invocation.return_value(pin_reply(method, pin))
        except ValueError as error:
            invocation.return_dbus_error(BLUEZ + ".Error.Rejected", str(error))
            self.finish(str(error))
        return GLib.SOURCE_REMOVE

    def pair_timeout(self):
        self.deadline_id = 0
        if self.phase in ("resolving-pair", "resolving-other"):
            self.finish("Device bonded, but Bluetooth service discovery timed out.")
        else:
            self.finish("Failed to pair within timeout.")
        return GLib.SOURCE_REMOVE

    def interrupted(self):
        self.finish("Pairing cancelled.")
        return GLib.SOURCE_CONTINUE

    def finish(self, message, status=1):
        if self.phase != "done":
            self.phase = "done"
            self.result = status
            log(message)
            self.loop.quit()

    def stop_timer(self, name):
        timer = getattr(self, name)
        if timer:
            GLib.source_remove(timer)
            setattr(self, name, 0)

    def close(self):
        for name in ("deadline_id", "retry_id", "check_id", "stdin_id"):
            self.stop_timer(name)
        if self.pin_request:
            _, invocation = self.pin_request
            invocation.return_dbus_error(BLUEZ + ".Error.Canceled", "Pairing ended.")
        if self.registered:
            self.cleanup_call("/org/bluez", MANAGER, "UnregisterAgent", GLib.Variant("(o)", (AGENT_PATH,)))
        self.cancellable.cancel()
        for subscription in self.subscriptions:
            self.bus.signal_unsubscribe(subscription)
        if self.agent_id:
            self.bus.unregister_object(self.agent_id)
        for source_id in self.signal_ids:
            GLib.source_remove(source_id)
        # BlueZ cancels its pending Pair operation when the initiating D-Bus
        # connection closes. CancelPairing itself is not scoped to its caller.
        try:
            self.bus.close_sync(None)
        except GLib.Error as error:
            log(f"Closing BlueZ connection: {error.message}")

    def cleanup_call(self, path, interface, method, args=None):
        try:
            self.call_sync(path, interface, method, args)
        except GLib.Error as error:
            log(f"BlueZ {method}: {error.message}")


def main(argv):
    try:
        options = parse_args(argv)
    except ValueError as error:
        log(error)
        return 2
    try:
        bus = open_system_bus()
    except GLib.Error as error:
        log(error.message)
        return 1
    return Pairing(bus, *options, sys.stdin.fileno()).run()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
