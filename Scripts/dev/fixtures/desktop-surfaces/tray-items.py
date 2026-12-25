"""Tray items on the case's private bus, changed and observed through stdin/stdout.

Each argument is an item ID; a trailing "!" makes the item a menu only. Every
line on stdin is a JSON list [id, status, tooltip title]. Every call an item
receives is printed as a JSON list.
"""
import json
import sys

import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

ITEM = "org.kde.StatusNotifierItem"
MENU = "com.canonical.dbusmenu"
PROPERTIES = "org.freedesktop.DBus.Properties"


def report(*call):
    print(json.dumps(call), flush=True)


class Item(dbus.service.Object):
    def __init__(self, bus, name, only_menu):
        self.name, self.only_menu = name, only_menu
        self.status, self.tooltip = "Active", ""
        super().__init__(bus, "/StatusNotifierItem")

    def change(self, status, tooltip):
        self.status, self.tooltip = status, tooltip
        self.NewStatus(status)
        self.NewToolTip()

    @dbus.service.method(PROPERTIES, in_signature="s", out_signature="a{sv}")
    def GetAll(self, _interface):
        tooltip = dbus.Struct(("", dbus.Array([], signature="(iiay)"), self.tooltip, ""), signature="sa(iiay)ss")
        return {"Category": "ApplicationStatus", "Id": self.name, "Title": self.name, "Status": self.status,
                "IconName": "applications-system", "ItemIsMenu": dbus.Boolean(self.only_menu),
                "Menu": dbus.ObjectPath("/Menu"), "ToolTip": tooltip}

    @dbus.service.method(PROPERTIES, in_signature="ss", out_signature="v")
    def Get(self, interface, key):
        return self.GetAll(interface)[key]

    @dbus.service.signal(ITEM, signature="s")
    def NewStatus(self, status):
        pass

    @dbus.service.signal(ITEM)
    def NewToolTip(self):
        pass

    @dbus.service.method(ITEM, in_signature="ii")
    def Activate(self, _x, _y):
        report("Activate", self.name)

    @dbus.service.method(ITEM, in_signature="ii")
    def SecondaryActivate(self, _x, _y):
        report("SecondaryActivate", self.name)

    @dbus.service.method(ITEM, in_signature="is")
    def Scroll(self, delta, orientation):
        report("Scroll", self.name, int(delta), str(orientation))


class Menu(dbus.service.Object):
    def __init__(self, bus):
        super().__init__(bus, "/Menu")

    def entry(self, ident):
        return {"label": "Action", "enabled": True, "visible": True} if ident else {"children-display": "submenu"}

    @dbus.service.method(PROPERTIES, in_signature="s", out_signature="a{sv}")
    def GetAll(self, _interface):
        return {"Version": dbus.UInt32(4), "TextDirection": "ltr", "Status": "normal",
                "IconThemePath": dbus.Array([], signature="s")}

    @dbus.service.method(PROPERTIES, in_signature="ss", out_signature="v")
    def Get(self, interface, key):
        return self.GetAll(interface)[key]

    @dbus.service.method(MENU, in_signature="iias", out_signature="u(ia{sv}av)")
    def GetLayout(self, parent, _depth, _names):
        children = [] if parent else [
            dbus.Struct((dbus.Int32(1), dbus.Dictionary(self.entry(1), signature="sv"),
                         dbus.Array([], signature="v")), signature="ia{sv}av", variant_level=1)]
        return dbus.UInt32(1), dbus.Struct(
            (dbus.Int32(parent), dbus.Dictionary(self.entry(parent), signature="sv"),
             dbus.Array(children, signature="v")), signature="ia{sv}av")

    @dbus.service.method(MENU, in_signature="aias", out_signature="a(ia{sv})")
    def GetGroupProperties(self, idents, _names):
        return [(ident, self.entry(ident)) for ident in idents]

    @dbus.service.method(MENU, in_signature="is", out_signature="v")
    def GetProperty(self, ident, key):
        return self.entry(ident)[key]

    @dbus.service.method(MENU, in_signature="i", out_signature="b")
    def AboutToShow(self, _ident):
        return False


def register(bus, name):
    try:
        watcher = bus.get_object("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher")
        dbus.Interface(watcher, "org.kde.StatusNotifierWatcher").RegisterStatusNotifierItem(name)
        return False
    except dbus.DBusException:
        return True


def main():
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    items, kept = {}, []
    for number, argument in enumerate(sys.argv[1:]):
        name = argument.removesuffix("!")
        bus = dbus.SessionBus(private=True)
        owned = dbus.service.BusName(f"org.kde.StatusNotifierItem.surface{number}", bus)
        items[name] = Item(bus, name, argument.endswith("!"))
        kept.append((bus, owned, Menu(bus)))
        if register(bus, owned.get_name()):
            GLib.timeout_add(100, register, bus, owned.get_name())
    loop = GLib.MainLoop()

    def command(stream, _condition):
        line = stream.readline()
        if not line:
            loop.quit()
            return False
        name, status, tooltip = json.loads(line)
        items[name].change(status, tooltip)
        return True

    GLib.io_add_watch(sys.stdin, GLib.IO_IN | GLib.IO_HUP, command)
    loop.run()


if __name__ == "__main__":
    main()
