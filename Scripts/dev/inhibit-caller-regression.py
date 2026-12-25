#!/usr/bin/env python3
"""Portal inhibitors and monitors end with the caller that made them (VM)."""
from gi.repository import Gio, GLib

import session_bus_driver as bus
from session_ownership_support import arguments, finish


FILES = ('Portals/InhibitPortal.qml', 'Portals/InhibitEntry.qml', 'Services/Power/IdleInhibitorService.qml',
         'Helpers/BusLease.qml', 'Helpers/ProcessLease.qml', 'Helpers/AsyncLease.js', 'Helpers/OwnedProcess.js',
         'Helpers/OwnedProcessChild.qml', 'Helpers/OwnedProcessStream.qml')
STUBS = {
    'Commons/I18n.qml': 'pragma Singleton\nimport QtQuick\nQtObject { function tr(key, values) { return key; } }\n',
    'Services/Locker/LockerService.qml': 'pragma Singleton\nimport QtQuick\n'
        'QtObject { property bool locked: false; property bool lockedHintAvailable: true }\n',
    'Services/Locker/LockObservationService.qml': 'pragma Singleton\nimport QtQuick\nQtObject { property bool active: false }\n',
    'Services/UI/ToastService.qml': 'pragma Singleton\nimport QtQuick\nQtObject {\n'
        '  property int notices: 0\n  function showNotice() { notices++; }\n}\n',
    'Services/UI/PanelService.qml': 'pragma Singleton\nimport QtQuick\nQtObject { property var lockScreen: null }\n',
}
ENTRY = r'''
import QtQuick
import Quickshell
import qs.Portals
import qs.Services.Locker
import qs.Services.Power
import qs.Services.UI

ShellRoot {
  Control {
    _commands: ({
      state: () => ({inhibitors: IdleInhibitorService.activeInhibitors.length, inhibited: IdleInhibitorService.isInhibited, toasts: ToastService.notices}),
      manual: on => on ? IdleInhibitorService.addManualInhibitor(null) : IdleInhibitorService.removeManualInhibitor(),
      release: () => InhibitPortal.releaseAll(),
      lock: on => { LockerService.locked = on; LockObservationService.active = on; }
    })
  }
  Component.onCompleted: {
    // The surface inhibitor stands in for the system-wide fallback process.
    IdleInhibitorService.nativeInhibitorAvailable = true;
    InhibitPortal.init();
  }
}
'''
IMPL = 'org.freedesktop.impl.portal.'
ROOT = '/org/freedesktop/portal/desktop'
DENIED = 'org.freedesktop.DBus.Error.AccessDenied'


def inhibit(connection, handle, app='app'):
    return bus.call(connection, bus.FIXTURE, ROOT, IMPL + 'Inhibit', 'Inhibit',
                    GLib.Variant('(ossua{sv})', (handle, app, '', 8, {'reason': GLib.Variant('s', 'playing')})))


def monitor(connection, handle, session):
    return bus.call(connection, bus.FIXTURE, ROOT, IMPL + 'Inhibit', 'CreateMonitor',
                    GLib.Variant('(ooss)', (handle, session, 'app', '')))


def close(connection, path, interface='Request'):
    return bus.call(connection, bus.FIXTURE, path, IMPL + interface, 'Close')


def drive(work):
    with bus.Shell(work) as shell:
        signals = []
        shell.control.signal_subscribe(None, IMPL + 'Inhibit', 'StateChanged', ROOT, None, Gio.DBusSignalFlags.NONE,
                                       lambda *args: signals.append(args[5].unpack()))

        def settled(name, inhibitors):
            bus.wait(lambda: shell.fixture('state')['inhibitors'] == inhibitors)
            state = shell.fixture('state')
            bus.equal(name, (state['inhibitors'], state['inhibited']), (inhibitors, inhibitors > 0))

        first, second = bus.connect(), bus.connect()
        shell.fixture('manual', True)
        toasts = shell.fixture('state')['toasts']
        bus.equal('inhibit replies with nothing', inhibit(first, '/r/a'), ())
        bus.equal('a second caller is granted too', inhibit(second, '/r/b'), ())
        bus.equal('one app is announced once', shell.fixture('state')['toasts'] - toasts, 1)
        settled('both callers and Keep Awake hold idle', 3)
        bus.check('a handle in use is refused', isinstance(inhibit(second, '/r/a'), str))
        settled('a refused request leaves nothing behind', 3)
        bus.equal('another caller cannot close a request', close(second, '/r/a'), DENIED)

        first.close_sync(None)
        settled('a caller that vanishes releases only its own request', 2)
        bus.check('its request object is gone', close(second, '/r/a') not in ((), DENIED))
        third = bus.connect()
        bus.equal('a restarted portal reuses the handle', inhibit(third, '/r/a'), ())
        settled('the new grant counts', 3)
        bus.equal('the owner closes its request', close(third, '/r/a'), ())
        settled('close releases it', 2)
        shell.fixture('release')
        settled('losing the backend name keeps Keep Awake', 1)
        shell.fixture('manual', False)
        settled('idle is free again', 0)

        fourth = bus.connect()
        bus.equal('monitor is granted', monitor(fourth, '/r/m', '/s/m'), (0,))
        bus.check('the first snapshot arrives', bus.wait(lambda: signals))
        bus.equal('it reports an unlocked running session', signals[:1],
                  [('/s/m', {'screensaver-active': False, 'session-state': 1})])
        bus.equal('a session in use is refused', monitor(second, '/r/n', '/s/m'), (2,))
        bus.equal('a request in use is refused', monitor(second, '/r/m', '/s/n'), (2,))
        bus.equal('session version', bus.call(fourth, bus.FIXTURE, '/s/m', bus.PROPERTIES, 'Get',
                                              GLib.Variant('(ss)', (IMPL + 'Session', 'version'))), (1,))
        signals.clear()
        shell.fixture('lock', True)
        bus.check('a lock change is announced', bus.wait(lambda: signals))
        bus.equal('to the live session', signals, [('/s/m', {'screensaver-active': True, 'session-state': 1})])
        fourth.close_sync(None)
        bus.check('a vanished caller loses its monitor',
                  bus.wait(lambda: close(second, '/s/m', 'Session') not in ((), DENIED)))
        signals.clear()
        bus.equal('the session path can be used again', monitor(second, '/r/m', '/s/m'), (0,))
        bus.wait(lambda: signals)
        shell.fixture('lock', False)
        bus.wait(lambda: len(signals) > 1)
        bus.equal('each state reaches the new session once', [row[1]['screensaver-active'] for row in signals], [True, False])
        bus.equal('the owner closes its session', close(second, '/s/m', 'Session'), ())
        signals.clear()
        shell.fixture('lock', True)
        shell.fixture('state')
        bus.wait(lambda: signals, 1)
        bus.equal('a closed session gets no more signals', signals, [])


if __name__ == '__main__':
    if not bus.main({'inhibit-caller': drive}):
        source = arguments(__doc__)
        finish([bus.run_driver('inhibit-caller', source, FILES, STUBS, ENTRY, __file__)])
