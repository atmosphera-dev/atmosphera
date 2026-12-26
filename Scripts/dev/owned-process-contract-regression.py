#!/usr/bin/env python3
"""The catalog of OwnedProcess importers, and the bus lease its open() carries (VM)."""
import copy
import json

from gi.repository import GLib

from owned_process_consumers import CATALOG, catalog_problems, discover, problems_in
import session_bus_driver as bus
from session_ownership_support import arguments, finish

FILES = ('Helpers/BusLease.qml', 'Helpers/AsyncLease.js', 'Helpers/OwnedProcess.js', 'Helpers/OwnedProcessStream.qml',
         'Scripts/python/desktop-bus-lease.py')
SAVER = 'org.freedesktop.ScreenSaver'
SAVER_PATH = '/ScreenSaver'
ENTRY = r'''
import DBus 1.0
import QtQuick
import Quickshell
import "Helpers"

ShellRoot {
  id: root
  property var errors: []
  Component {
    id: leaseFactory
    BusLease {
      bus: SessionBus
      service: "org.freedesktop.ScreenSaver"
      kind: "screensaver"
      onFailed: error => root.errors = root.errors.concat([error])
    }
  }
  property var lease: null
  Control {
    _commands: ({
      state: () => ({phase: root.lease?.state.phase ?? "", error: root.lease?.state.error ?? "", errors: root.errors}),
      create: () => { root.errors = []; root.lease = leaseFactory.createObject(root); },
      want: reason => root.lease.setWanted("/ScreenSaver", reason ? {key: reason, reason: reason} : null),
      destroy: () => { root.lease.destroy(); root.lease = null; }
    })
  }
}
'''


class ScreenSaver:
    """The other end: it records who called, and refuses when it is told to."""
    XML = f'''<node><interface name="{SAVER}">
      <method name="Inhibit"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="u" direction="out"/></method>
      <method name="UnInhibit"><arg type="u" direction="in"/></method></interface></node>'''

    def __init__(self):
        self.calls, self.refuse, self.gone, self.held = [], None, [], None
        self.connection = bus.connect()
        node = bus.Gio.DBusNodeInfo.new_for_xml(self.XML)
        self.connection.register_object(SAVER_PATH, node.interfaces[0], self.called, None, None)
        self.connection.signal_subscribe(bus.DBUS, bus.DBUS, 'NameOwnerChanged', '/org/freedesktop/DBus', None,
                                         bus.Gio.DBusSignalFlags.NONE, self.owner_changed)
        bus.own(self.connection, SAVER)

    def called(self, _connection, sender, _path, _interface, method, parameters, invocation):
        self.calls.append((method, sender, parameters.unpack()))
        if self.refuse == method:
            invocation.return_dbus_error(SAVER + '.Refused', 'told to refuse')
        elif self.held == method:
            self.invocation = invocation
        else:
            invocation.return_value(GLib.Variant('(u)', (len(self.calls),)) if method == 'Inhibit' else None)

    def owner_changed(self, *arguments):
        name, _old, new = arguments[5].unpack()
        if not new:
            self.gone.append(name)


def lease(work):
    saver = ScreenSaver()
    with bus.Shell(work) as shell:
        def phase(name, expected):
            bus.wait(lambda: shell.fixture('state')['phase'] == expected)
            bus.equal(name, shell.fixture('state')['phase'], expected)

        def closed(name, sender):
            bus.check(name, bus.wait(lambda: sender in saver.gone), dict(sender=sender, gone=saver.gone))

        def fresh():
            saver.calls.clear()
            shell.fixture('create')

        fresh()
        shell.fixture('want', 'playing')
        phase('a lease is held', 'held')
        method, sender, parameters = saver.calls[0]
        bus.equal('for the caller\'s reason', (method, parameters), ('Inhibit', ('Atmosphera', 'playing')))
        bus.check('from a connection of its own, open while it is held', sender not in saver.gone
                  and bus.call(saver.connection, bus.DBUS, '/org/freedesktop/DBus', bus.DBUS, 'NameHasOwner',
                               GLib.Variant('(s)', (sender,))) == (True,))
        shell.fixture('want')
        closed('closing its input ends that connection', sender)
        bus.equal('after the same sender gave the cookie back', saver.calls[1:], [('UnInhibit', sender, (1,))])
        phase('and the lease is over', 'idle')
        bus.equal('without an error', shell.fixture('state')['errors'], [])

        saver.calls.clear()
        shell.fixture('want', 'again')
        phase('it can be taken again', 'held')
        again = saver.calls[0][1]
        bus.check('on a new connection', again != sender)
        shell.fixture('destroy')
        closed('a destroyed owner ends the connection too', again)

        fresh()
        saver.refuse = 'Inhibit'
        shell.fixture('want', 'refused')
        bus.wait(lambda: shell.fixture('state')['errors'])
        state = shell.fixture('state')
        bus.check('a refused acquire is reported once', len(state['errors']) == 1 and 'acquire: ' in state['errors'][0]
                  and 'told to refuse' in state['errors'][0], state)
        bus.check('and holds nothing', state['phase'] != 'held', state)
        closed('its connection is closed', saver.calls[0][1])
        shell.fixture('destroy')

        fresh()
        saver.refuse = 'UnInhibit'
        shell.fixture('want', 'stuck')
        phase('a lease that cannot be given back is held', 'held')
        shell.fixture('want')
        closed('its connection is closed anyway', saver.calls[0][1])
        bus.wait(lambda: shell.fixture('state')['errors'])
        errors = shell.fixture('state')['errors']
        bus.check('and the refusal is reported', len(errors) == 1 and 'release: ' in errors[0], errors)
        shell.fixture('destroy')

        fresh()
        saver.refuse, saver.held = None, 'Inhibit'
        shell.fixture('want', 'slow')
        bus.check('an acquire without an answer is under way', bus.wait(lambda: saver.calls))
        bus.check('and not held', shell.fixture('state')['phase'] != 'held', shell.fixture('state'))
        shell.fixture('want')
        saver.held = None
        saver.invocation.return_value(GLib.Variant('(u)', (9,)))
        closed('withdrawn meanwhile, it ends once answered', saver.calls[0][1])
        bus.equal('after giving that cookie back', saver.calls[1:], [('UnInhibit', saver.calls[0][1], (9,))])
        phase('never having been held', 'idle')


def catalog(source):
    """The current tree passes, and each kind of drift is named."""
    rows = json.loads((source / CATALOG).read_text())
    importers = discover(source)
    path = rows[0]['path']
    row = copy.deepcopy(rows[0])

    def changed(**values):
        return [dict(row, **values), *rows[1:]]
    outcomes = [('current tree', problems_in(source), [])]
    for name, found, listed, expected in (
            ('new importer', dict(importers, **{'New.qml': ['run']}), rows, ['importer without contracts: New.qml']),
            ('removed importer', {key: value for key, value in importers.items() if key != path}, rows, [f'no longer an importer: {path}']),
            ('listed twice', importers, [*rows, row], [f'listed twice: {path}']),
            ('unknown contract', importers, changed(contracts=[*row['contracts'], 'magic']), [f'unknown contract: {path}: magic']),
            ('no contracts', importers, changed(contracts=[]), [f'contracts do not match the calls: {path}']),
            ('another call', dict(importers, **{path: ['open']}), rows, [f"calls changed: {path}: {row['calls']} -> ['open']"])):
        outcomes.append((name, catalog_problems(found, listed), expected))
    for name, actual, expected in outcomes:
        print(('PASS ' if actual == expected else 'FAIL ') + 'catalog: ' + name + ('' if actual == expected else f' {actual}'), flush=True)
    return all(actual == expected for _, actual, expected in outcomes)


if __name__ == '__main__':
    if not bus.main({'bus-lease': lease}):
        tree = arguments(__doc__)
        finish([catalog(tree), bus.run_driver('bus-lease', tree, FILES, {}, ENTRY, __file__)])
