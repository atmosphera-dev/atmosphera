#!/usr/bin/env python3
"""Pair one selected device with BlueZ using Atmosphera's line protocol."""

import json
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
# Agent1 methods whose D-Bus reply waits for the user's answer.
HELD_REQUESTS = {
    "RequestPinCode": "pin",
    "RequestPasskey": "passkey",
    "RequestConfirmation": "confirm",
    "RequestAuthorization": "authorize",
    "AuthorizeService": "service",
}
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


def emit(line):
    """Write one protocol line. Only these lines may carry a pairing code."""
    print(line, flush=True)


def parse_args(argv):
    if len(argv) < 4:
        raise ValueError("Usage: bluetooth-pair.py <addr> <pairWaitSeconds> <attempts> <intervalSec> [devicePath]")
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
    return address.upper(), wait, attempts, interval, argv[4] if len(argv) > 4 else ""


def find_device(objects, address, selected=""):
    """Return the selected device object. Only without one does the address decide."""
    if selected:
        props = objects.get(selected, {}).get(DEVICE)
        return (selected, props) if props else None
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


def describe_prompt(method, args):
    """Return what the user must see for one Agent1 request, without its ID."""
    if method == "DisplayPinCode":
        return {"kind": "display", "code": args[1]}
    if method == "DisplayPasskey":
        return {"kind": "display", "code": f"{args[1]:06d}", "entered": args[2]}
    prompt = {"kind": HELD_REQUESTS[method]}
    if method == "RequestConfirmation":
        prompt["code"] = f"{args[1]:06d}"
    elif method == "AuthorizeService":
        prompt["service"] = args[1]
    return prompt


def parse_answer(line, prompt):
    """Return (accept, value) when the line answers this prompt, otherwise None."""
    try:
        answer = json.loads(line)
    except ValueError:
        return None
    if not isinstance(answer, dict) or type(answer.get("id")) is not int or answer["id"] != prompt["id"]:
        return None
    accept, value = answer.get("accept"), answer.get("value")
    if not isinstance(accept, bool):
        return None
    if accept and prompt["kind"] in ("pin", "passkey") and not isinstance(value, str):
        return None
    return accept, value


def trust_after(trust, changed):
    """Return whose trust the device has after a property change.

    "none" is none of ours. "requested" is ours without a reply, and "withdrawn" the same
    after somebody withdrew it. "own" is ours. BlueZ doesn't say who set Trusted. Two clients
    setting it at the same time look like one, and that counts as ours: a refused device must
    not stay trusted, and trusting it again is easy.
    """
    trusted = changed.get("Trusted")
    if trusted is False:
        return {"requested": "withdrawn", "own": "none"}.get(trust, trust)
    return "requested" if trusted and trust == "withdrawn" else trust


def trust_confirmed(trust):
    """Return whose trust it is once BlueZ has replied. It signals its changes before the reply."""
    return {"requested": "own", "withdrawn": "none"}.get(trust, trust)


def leaves_connection(asked, connected, pending):
    """Whether this attempt made a connection, or asked for one that can still come up."""
    return asked and bool(connected or pending)


def open_system_bus():
    address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SYSTEM, None)
    flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    return Gio.DBusConnection.new_for_address_sync(address, flags, None, None)


class Pairing:
    def __init__(self, bus, address, wait, attempts, interval, input_fd, selected=""):
        self.bus = bus
        self.address = address
        self.selected = selected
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
        self.prompt = None
        self.prompt_id = 0
        self.held = None
        self.next_step = None
        self.refused = False
        self.trust = "none"
        self.link_asked = False
        self.connect_pending = False
        self.input_buffer = b""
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
        match = find_device(self.objects, self.address, self.selected)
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
        self.trust = trust_after(self.trust, changed)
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
            self.connected()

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
        # BlueZ asks the default agent about services, whoever started the pairing. It
        # keeps the previous default agent and returns to it when this one unregisters
        # or disconnects. Until then, requests of other devices are rejected here.
        self.call("/org/bluez", MANAGER, "RequestDefaultAgent",
                  GLib.Variant("(o)", (AGENT_PATH,)), self.default_requested)

    def default_requested(self, _reply, error):
        if error:
            # BlueZ may want a permission for this. Pairing itself works without it.
            log(f"Could not become the default pairing agent: {error.message}")
        if self.paired():
            self.trust_device()
            return
        self.begin_pair()

    def begin_pair(self):
        self.retry_id = 0
        self.phase = "pairing"
        self.ask_connection()
        self.call(self.device, DEVICE, "Pair", None, self.pair_finished, DBUS_NO_TIMEOUT)
        return GLib.SOURCE_REMOVE

    def pair_finished(self, _reply, error):
        remote_error = Gio.DBusError.get_remote_error(error) if error else None
        if remote_error == BLUEZ + ".Error.InProgress":
            # Somebody else is pairing the device, so the connection is theirs.
            self.link_asked = False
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
        self.stop_timer("retry_id")
        self.when_answered(self.set_trusted)

    def when_answered(self, step):
        """Take the next step now, or once the user accepts the held request.

        BlueZ can ask while Pair or Trusted is still under way.
        """
        if not self.held:
            step()
            return
        self.phase = "awaiting-answer"
        self.next_step = step
        if not self.deadline_id:
            self.deadline_id = GLib.timeout_add(self.wait_ms, self.pair_timeout)

    def set_trusted(self):
        self.phase = "trusting"
        self.stop_timer("deadline_id")
        self.trust = "none" if self.props.get("Trusted") else "requested"
        log("Device is paired. Trusting...")
        self.call(self.device, PROPERTIES, "Set",
                  GLib.Variant("(ssv)", (DEVICE, "Trusted", GLib.Variant("b", True))), self.trusted)

    def trusted(self, _reply, error):
        if error:
            self.finish(f"Could not trust device: {error.message}")
        else:
            self.trust = trust_confirmed(self.trust)
            log("Connecting...")
            self.connect_device()

    def connect_device(self):
        self.retry_id = 0
        self.when_answered(self.start_connect)
        return GLib.SOURCE_REMOVE

    def start_connect(self):
        self.stop_timer("deadline_id")
        if self.attempts <= 0:
            self.finish("Failed to connect after all attempts.")
            return
        self.attempts -= 1
        self.phase = "connecting"
        self.ask_connection()
        self.connect_pending = True
        self.call(self.device, DEVICE, "Connect", None, self.connect_finished, CALL_TIMEOUT + self.interval_ms)

    def ask_connection(self):
        """Pair and Connect bring up a connection. One that exists already is not ours to end."""
        self.link_asked = self.link_asked or not self.props.get("Connected")

    def connected(self):
        self.stop_timer("retry_id")
        self.stop_timer("check_id")
        self.when_answered(self.succeed)

    def succeed(self):
        """The only successful end: connected, every prompt answered and each answer applied."""
        self.stop_timer("deadline_id")
        if self.props.get("Connected"):
            self.finish("Connected successfully, we are done here.", 0)
        else:
            self.retry_connect()

    def connect_finished(self, _reply, error):
        remote_error = Gio.DBusError.get_remote_error(error) if error else None
        # Without a reply BlueZ may still be connecting.
        self.connect_pending = bool(error and not remote_error)
        if remote_error == BLUEZ + ".Error.AlreadyConnected":
            self.props["Connected"] = True
        if self.props.get("Connected"):
            self.connected()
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
        if method in HELD_REQUESTS:
            self.hold_request(method, args, invocation)
        elif method in ("DisplayPinCode", "DisplayPasskey"):
            self.display_code(method, args, invocation)
        else:
            invocation.return_value(None)
            if method == "Cancel":
                self.agent_cancelled()
            elif method == "Release":
                self.registered = False
                self.finish("BlueZ released the pairing agent.")

    def reject_second_request(self, invocation):
        invocation.return_dbus_error(BLUEZ + ".Error.Rejected", "Another pairing request is already pending.")

    def hold_request(self, method, args, invocation):
        if self.held:
            self.reject_second_request(invocation)
            return
        self.held = method, invocation
        self.show_prompt(describe_prompt(method, args))
        self.stdin_id = GLib.io_add_watch(self.input_fd, GLib.PRIORITY_DEFAULT,
                                          GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.read_answers)

    def display_code(self, method, args, invocation):
        if self.held:
            self.reject_second_request(invocation)
            return
        invocation.return_value(None)
        self.show_prompt(describe_prompt(method, args))

    def agent_cancelled(self):
        # BlueZ also uses Cancel to end a display. Pair then reports the outcome.
        if self.prompt and not self.held:
            self.clear_prompt()
        else:
            self.finish("BlueZ cancelled pairing.")

    def show_prompt(self, prompt):
        """Show a prompt. Progress on the code already displayed keeps its ID."""
        current = self.prompt
        if not (current and current["kind"] == prompt["kind"] == "display" and current["code"] == prompt["code"]):
            self.clear_prompt()
            self.prompt_id += 1
        self.prompt = {"id": self.prompt_id, **prompt}
        emit("PROMPT " + json.dumps(self.prompt))

    def clear_prompt(self):
        if self.prompt:
            prompt, self.prompt = self.prompt, None
            emit(f"PROMPT_CLEARED {prompt['id']}")

    def settle_request(self, reply=None, error=None, message=""):
        """Reply to the held request once and end its prompt."""
        _, invocation = self.held
        self.held = None
        self.stop_timer("stdin_id")
        if error:
            self.refused = True
            invocation.return_dbus_error(f"{BLUEZ}.Error.{error}", message)
        else:
            invocation.return_value(reply)
        self.clear_prompt()

    def read_answers(self, _channel, _condition):
        chunk = os.read(self.input_fd, 4096)
        if not chunk:
            self.settle_request(error="Canceled", message="Pairing input closed.")
            self.finish("Pairing cancelled while waiting for input.")
            return GLib.SOURCE_CONTINUE
        *lines, self.input_buffer = (self.input_buffer + chunk).split(b"\n")
        for line in lines:
            answer = parse_answer(line, self.prompt) if self.held else None
            if answer:
                self.apply_answer(*answer)
        return GLib.SOURCE_CONTINUE

    def apply_answer(self, accept, value):
        if not accept:
            self.settle_request(error="Rejected", message="The user rejected pairing.")
            self.finish("Pairing rejected.")
            return
        method, _ = self.held
        try:
            reply = pin_reply(method, value.strip()) if method in ("RequestPinCode", "RequestPasskey") else None
        except ValueError as error:
            self.settle_request(error="Rejected", message=str(error))
            self.finish(str(error))
            return
        self.settle_request(reply)
        if self.phase == "awaiting-answer":
            self.next_step()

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
        for name in ("deadline_id", "retry_id", "check_id"):
            self.stop_timer(name)
        if self.held:
            self.settle_request(error="Canceled", message="Pairing ended.")
        self.clear_prompt()
        if self.refused:
            self.take_back()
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

    def take_back(self):
        """Undo what this attempt did before the user refused or didn't answer."""
        if self.trust != "none":
            self.cleanup_call(self.device, PROPERTIES, "Set",
                              GLib.Variant("(ssv)", (DEVICE, "Trusted", GLib.Variant("b", False))))
        if leaves_connection(self.link_asked, self.props.get("Connected"), self.connect_pending):
            self.cleanup_call(self.device, DEVICE, "Disconnect")

    def cleanup_call(self, path, interface, method, args=None):
        try:
            self.call_sync(path, interface, method, args)
        except GLib.Error as error:
            log(f"BlueZ {method}: {error.message}")


def main(argv):
    try:
        *options, selected = parse_args(argv)
    except ValueError as error:
        log(error)
        return 2
    try:
        bus = open_system_bus()
    except GLib.Error as error:
        log(error.message)
        return 1
    return Pairing(bus, *options, sys.stdin.fileno(), selected).run()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
