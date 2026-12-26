#!/usr/bin/env python3
"""Every valid Locker1 request ID is plain data (VM, private bus).

LockClient and its D-Bus endpoint are real; the lock surface and PAM are
controlled stand-ins, so this is not evidence of a native lock.
"""
from gi.repository import Gio, GLib

import session_bus_driver as bus
from session_ownership_support import arguments, finish, run_case


FILES = ('Services/Locker/LockClient.qml', 'Services/Locker/LockerService.qml', 'Services/Locker/LogindLockObservation.qml',
         'Helpers/LogindLockObservation.js', 'Helpers/LockerRequestKeys.js', 'Helpers/OwnedProcess.js', 'Helpers/OwnedProcessChild.qml')
STUBS = {
    'Scripts/python/locker-unit.py': '''import json, os, sys
if sys.argv[1] == "prepare-report":
    print(json.dumps({"ok": True, "value": {"path": os.environ["CASE_WORK"] + "/report.json", "token": "t", "identity": {"pid": 1}}}))
''',
}
ENTRY = r'''
import QtQuick
import Quickshell
import qs.Services.Locker

ShellRoot {
  id: root
  QtObject {
    id: surface
    property bool locked: false
    property bool secure: false
    signal lockStateChanged
    signal secureStateChanged
  }
  QtObject {
    id: pam
    signal unlocked
    function retire() {}
  }
  LockClient { id: client; endpoint: surface; auth: pam; prepared: true }
  function observed(id, owner) {
    // The older service had no lookup of its own; its consumer read the map.
    return (LockerService.contractObservation ? LockerService.contractObservation(id, owner) : LockerService.contractObservations[id]?.[owner]) || null;
  }
  Control {
    _commands: ({
      requested: () => client.requested,
      secure: () => { surface.secure = true; surface.secureStateChanged(); },
      unlock: () => {
        pam.unlocked();
        surface.secure = false;
        surface.secureStateChanged();
      },
      // A request that arrives just before the lock ends, in one turn.
      joinThenEnd: job => {
        client.contractRequest(job.id);
        if (job.unlock)
          pam.unlocked();
        else
          surface.locked = false;
        surface.secure = false;
        surface.secureStateChanged();
        return client.contractState(job.id);
      },
      observe: ids => {
        const owner = LockerService.contractOwner, revision = LockerService._contractRevision;
        const before = ids.map(id => root.observed(id, owner));
        const published = LockerService.contractObservations;
        for (const id of ids)
          LockerService._observe(owner, revision, id, "secured");
        return {before: before, after: ids.map(id => root.observed(id, owner)?.secured === true), untouched: Object.keys(published).length,
                stranger: root.observed(ids[0], ":1.999")};
      }
    })
  }
}
'''
UNITS = r'''
import QtQuick
import Quickshell
import "Helpers/LockerRequestKeys.js" as Keys

ShellRoot {
  Sequence {
    id: sequence
    steps: [
      {
        name: "own keys",
        then: () => {
          const ids = ["plain", "constructor", "toString", "hasOwnProperty", "valueOf", "__proto__"];
          sequence.equal("an empty map has none of them", ids.map(id => [Keys.has(Keys.empty(), id), Keys.get(Keys.empty(), id, "none")]), ids.map(() => [false, "none"]));
          let map = Keys.empty();
          for (const id of ids)
            map = Keys.put(map, id, id);
          sequence.equal("each is stored under its own name", [Object.keys(map).sort(), ids.map(id => Keys.get(map, id, null))], [ids.slice().sort(), ids]);
          sequence.equal("a false value is still present", Keys.get(Keys.put(null, "plain", false), "plain", true), false);
          const next = Keys.put(map, "plain", "changed");
          sequence.equal("a published map is not edited", [map.plain, next.plain], ["plain", "changed"]);
          const changes = Keys.empty();
          for (const id of ["__proto__", "plain", "new"])
            changes[id] = "together";
          const all = Keys.putAll(map, changes);
          sequence.equal("several changes make one new map", [Keys.get(all, "__proto__"), Keys.get(all, "plain"), Keys.get(all, "new"), Keys.get(all, "constructor"), Keys.get(map, "plain"), Keys.has(map, "new")],
                         ["together", "together", "together", "constructor", "plain", false]);
          sequence.equal("inherited names of a foreign object are not copied", Object.keys(Keys.put(Object.create({inherited: 1}), "own", 1)), ["own"]);
        }
      }
    ]
  }
}
'''
NAME, PATH, IFACE = 'app.atmosphera.Locker', '/app/atmosphera/Locker', 'app.atmosphera.Locker1'
EARLY = ['plain', 'constructor', 'toString', 'hasOwnProperty', '__proto__', '1', 'x' * 128]
LATE = ['valueOf', 'isPrototypeOf']


def drive(work):
    with bus.Shell(work) as shell:
        signals = []
        shell.control.signal_subscribe(None, IFACE, None, PATH, None, Gio.DBusSignalFlags.NONE,
                                       lambda *args: signals.append((args[4], *args[5].unpack())))
        ready = bus.wait(lambda: shell.fixture('requested') is True)
        bus.check('the locker is acquiring', ready)
        bus.wait(lambda: bus.call(shell.control, bus.DBUS, '/org/freedesktop/DBus', bus.DBUS, 'NameHasOwner',
                                  GLib.Variant('(s)', (NAME,))) == (True,))

        def request(name):
            return bus.call(shell.control, NAME, PATH, IFACE, 'LockRequest', GLib.Variant('(s)', (name,)))

        def states(names):
            return [bus.call(shell.control, NAME, PATH, IFACE, 'RequestState', GLib.Variant('(s)', (name,)))[0] for name in names]

        bus.equal('unseen requests are unknown', states(EARLY + LATE), ['unknown'] * 9)
        bus.equal('all are accepted', [request(name) for name in EARLY], [()] * len(EARLY))
        request('constructor')
        bus.equal('and wait for the lock', states(EARLY), ['pending'] * len(EARLY))
        bus.equal('invalid IDs are still refused', [request(name) for name in ('', 'a b', 'x' * 129)], [IFACE + '.Error.InvalidRequest'] * 3)
        bus.equal('observations start empty and are kept per owner', shell.fixture('observe', EARLY + LATE),
                  dict(before=[None] * 9, after=[True] * 9, untouched=0, stranger=None))
        shell.fixture('secure')
        bus.wait(lambda: len(signals) >= len(EARLY))
        bus.equal('each request is told once that it is secure', sorted(signals), sorted(('Secured', name) for name in EARLY))
        bus.equal('late requests join the secure lock', [request(name) for name in LATE], [()] * 2)
        bus.wait(lambda: len(signals) >= 9)
        bus.equal('and are told too', signals[len(EARLY):], [('Secured', name) for name in LATE])
        bus.equal('all are secure', states(EARLY + LATE), ['secure'] * 9)
        signals.clear()
        shell.fixture('unlock')
        bus.wait(lambda: len(signals) >= 9)
        bus.equal('each is told once that the user unlocked', sorted(signals), sorted(('Unlocked', name) for name in EARLY + LATE))


def ending(unlock, state, expected):
    """What a caller hears when its request joins a lock that ends at once."""
    def drive_ending(work):
        with bus.Shell(work) as shell:
            signals = []
            shell.control.signal_subscribe(None, IFACE, None, PATH, None, Gio.DBusSignalFlags.NONE,
                                           lambda *args: signals.append((args[4], *args[5].unpack())))
            bus.check('the locker is acquiring', bus.wait(lambda: shell.fixture('requested') is True))
            bus.wait(lambda: bus.call(shell.control, bus.DBUS, '/org/freedesktop/DBus', bus.DBUS, 'NameHasOwner',
                                      GLib.Variant('(s)', (NAME,))) == (True,))
            shell.fixture('secure')
            bus.equal('the request ends with the lock', shell.fixture('joinThenEnd', {'id': 'late', 'unlock': unlock}), state)
            # Its last signal is out before the locker quits, and this bus keeps the order.
            bus.check('the locker quits', bus.wait(lambda: shell.child.poll() is not None))
            bus.call(shell.control, bus.DBUS, '/org/freedesktop/DBus', bus.DBUS, 'GetId')
            while GLib.MainContext.default().iteration(False):
                pass
            bus.equal('and the caller hears', signals, expected)
    return drive_ending


ENDINGS = {
    'locker-request-late-unlock': ending(True, 'unlocked', [('Secured', 'late'), ('Unlocked', 'late')]),
    'locker-request-late-finish': ending(False, 'failed', []),
}


if __name__ == '__main__':
    if not bus.main({'locker-request-keys': drive, **ENDINGS}):
        source = arguments(__doc__)
        finish([run_case('locker-request-keys-units', source, FILES, STUBS, UNITS),
                *(bus.run_driver(case, source, FILES, STUBS, ENTRY, __file__) for case in ('locker-request-keys', *ENDINGS))])
