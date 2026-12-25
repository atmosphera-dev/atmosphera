"""Notification client on the fixture's private bus, driven by JSON lines."""

import json
import os
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

NAME = "org.freedesktop.Notifications"
PATH = "/org/freedesktop/Notifications"
bus = Gio.bus_get_sync(Gio.BusType.SESSION)


def report(**message):
    print(json.dumps(message), flush=True)


def call(method, arguments, reply=None, destination=NAME, path=PATH, interface=NAME):
    return bus.call_sync(destination, path, interface, method, arguments,
                         reply and GLib.VariantType(reply), Gio.DBusCallFlags.NONE, -1, None)


def signalled(_bus, sender, _path, _interface, member, arguments):
    owner = call("GetNameOwner", GLib.Variant("(s)", (NAME,)), "(s)", "org.freedesktop.DBus",
                 "/org/freedesktop/DBus", "org.freedesktop.DBus").unpack()[0]
    report(event=member, arguments=arguments.unpack(), fromServer=sender == owner)


def notify(command):
    actions = [part for key in command.get("actions", []) for part in (key, key.title())]
    hints = {"resident": GLib.Variant("b", True)} if command.get("resident") else {}
    identifier = call("Notify", GLib.Variant("(susssasa{sv}i)", (
        "fixture", command.get("replaces", 0), "", command["summary"], command.get("body", ""),
        actions, hints, command.get("timeout", 0))), "(u)").unpack()[0]
    report(event="notified", id=identifier, summary=command["summary"])


def handle(command):
    if command["do"] == "notify":
        notify(command)
    else:
        call("CloseNotification", GLib.Variant("(u)", (command["id"],)))
        report(event="close-returned", id=command["id"])


def readable(descriptor, _condition):
    """One wakeup may bring several commands, or part of one."""
    global pending
    data = os.read(descriptor, 65536)
    if not data:
        loop.quit()
        return GLib.SOURCE_REMOVE
    *lines, pending = (pending + data).split(b"\n")
    for line in lines:
        handle(json.loads(line))
    return GLib.SOURCE_CONTINUE


pending = b""
loop = GLib.MainLoop()
# Any sender: a signal from a process that is not the server is a failure to see.
bus.signal_subscribe(None, NAME, None, PATH, None, Gio.DBusSignalFlags.NONE, signalled)
GLib.io_add_watch(sys.stdin.fileno(), GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, readable)
report(event="ready")
loop.run()
