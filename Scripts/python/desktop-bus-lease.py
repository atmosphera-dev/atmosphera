#!/usr/bin/env python3
"""Hold one desktop resource on a private bus connection, until owner EOF.

Calls block only this worker. If EOF comes during acquire, release the exact
result as soon as it arrives. Disconnect is the final cleanup fence on an
unknown result or process death; this worker never shares its sender.
"""
import argparse
import json
import select
import sys

import dbus
import dbus.mainloop.glib
from gi.repository import GLib


class ScreenSaver:
    def __init__(self, bus, peer, path, reason):
        self.bus = bus
        self.endpoint = (peer, path, 'org.freedesktop.ScreenSaver')
        self.reason = reason

    def acquire(self):
        cookie = self.bus.call_blocking(*self.endpoint, 'Inhibit', 'ss', ('Atmosphera', self.reason))
        if not isinstance(cookie, dbus.UInt32):
            raise ValueError('Inhibit did not return a uint32 cookie')
        return cookie

    def release(self, cookie):
        self.bus.call_blocking(*self.endpoint, 'UnInhibit', 'u', (cookie,))


class Discovery:
    def __init__(self, bus, peer, path):
        self.bus = bus
        self.endpoint = (peer, path, 'org.bluez.Adapter1')

    def acquire(self):
        self.bus.call_blocking(*self.endpoint, 'StartDiscovery', '', ())
        return None

    def release(self, _token):
        self.bus.call_blocking(*self.endpoint, 'StopDiscovery', '', ())


def notify(emit, event, *values):
    try:
        emit(event, *values)
    except BrokenPipeError:
        # Shell death closes both pipes; a lost receipt must not skip release.
        pass


def run_lease(lease, withdrawn, wait, emit):
    phase = 'acquire'
    try:
        if withdrawn():
            return 0
        token = lease.acquire()
        try:
            notify(emit, 'held')
            wait()
        finally:
            phase = 'release'
            lease.release(token)
        notify(emit, 'released')
    except (dbus.DBusException, OSError, ValueError) as error:
        notify(emit, 'error', f'{phase}: {error}')
        return 1
    finally:
        lease.bus.close()
    return 0


def owner_withdrawn():
    poller = select.poll()
    poller.register(sys.stdin.fileno(), select.POLLHUP | select.POLLERR)
    return bool(poller.poll(0))


def wait_for_owner(bus, peer):
    loop = GLib.MainLoop()

    def on_eof(_fd, _condition):
        loop.quit()
        return GLib.SOURCE_REMOVE

    def on_peer_disconnected(_name, _old, new):
        if not new:
            loop.quit()

    watch = bus.add_signal_receiver(on_peer_disconnected, signal_name='NameOwnerChanged',
                                    dbus_interface='org.freedesktop.DBus', bus_name='org.freedesktop.DBus',
                                    path='/org/freedesktop/DBus', arg0=peer)
    # Subscribe first, then query; a peer lost between acquire and this wait
    # must not keep a helper alive forever. Watch the unique name, not the alias.
    if owner_withdrawn() or not bus.name_has_owner(peer):
        watch.remove()
        return
    source = GLib.io_add_watch(sys.stdin.fileno(), GLib.PRIORITY_DEFAULT,
                               GLib.IO_HUP | GLib.IO_ERR, on_eof)
    try:
        loop.run()
    finally:
        if GLib.MainContext.default().find_source_by_id(source):
            GLib.source_remove(source)
        watch.remove()


def emit(event, message=''):
    print(json.dumps({'event': event, 'message': message}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=('screensaver', 'discovery'))
    parser.add_argument('peer')
    parser.add_argument('path')
    parser.add_argument('reason', nargs='?', default='')
    args = parser.parse_args()
    if not args.peer.startswith(':'):
        parser.error('A unique provider name is required')
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    if args.kind == 'screensaver':
        lease = ScreenSaver(dbus.SessionBus(private=True), args.peer, args.path, args.reason)
    else:
        lease = Discovery(dbus.SystemBus(private=True), args.peer, args.path)

    def wait():
        wait_for_owner(lease.bus, args.peer)

    return run_lease(lease, owner_withdrawn, wait, emit)


if __name__ == '__main__':
    raise SystemExit(main())
