#!/usr/bin/env python3
"""Lock observation against a controlled logind on a private bus (VM).

The consumers are the production services; the lock owner is a stub, so this is
not evidence of a native lock.
"""
import os

from gi.repository import Gio, GLib

import session_bus_driver as bus
from session_ownership_support import arguments, finish, run_case


FILES = ('Services/Locker/LockerService.qml', 'Services/Locker/LogindLockObservation.qml',
         'Services/Locker/LockObservationService.qml', 'Helpers/LogindLockObservation.js', 'Helpers/LockObservation.js',
         'Helpers/LockerRequestKeys.js', 'Portals/InhibitPortal.qml', 'Portals/InhibitEntry.qml',
         'Services/Keyboard/InputMethodService.qml', 'Services/UI/HotCornersService.qml', 'Services/UI/HotCornersController.qml')
STUBS = {
    'Commons/I18n.qml': 'pragma Singleton\nimport QtQuick\nQtObject { function tr(key, values) { return key; } }\n',
    'Commons/Settings.qml': '''pragma Singleton
import QtQuick
QtObject {
  property bool isLoaded: true
  property var data: ({general: {hotCorners: {delayMs: 200, topLeft: "true", topRight: "", bottomLeft: "", bottomRight: ""}}})
}
''',
    'Services/Compositor/NiriIpcStatus.qml': 'pragma Singleton\nimport QtQuick\nQtObject { property bool isNiriSession: true }\n',
    'Services/Control/IPCService.qml': 'pragma Singleton\nimport QtQuick\nQtObject { function invokePanelCommand() { return true; } }\n',
    'Services/Locker/LockOwnerService.qml': 'pragma Singleton\nimport QtQuick\n'
        'QtObject { property bool secure: false; property string state: "unlocked" }\n',
    'Services/Power/IdleInhibitorService.qml': 'pragma Singleton\nimport QtQuick\nQtObject { property var activeInhibitors: [] }\n',
    'Services/UI/ToastService.qml': 'pragma Singleton\nimport QtQuick\nQtObject {}\n',
    'Services/UI/PanelService.qml': 'pragma Singleton\nimport QtQuick\nQtObject {\n'
        '  property var lockScreen: ({active: false})\n}\n',
}
ENTRY = r'''
import QtQuick
import Quickshell
import qs.Portals
import qs.Services.Compositor
import qs.Services.Keyboard
import qs.Services.Locker
import qs.Services.UI

ShellRoot {
  id: root
  property int unlocks: 0
  Connections {
    target: LockerService
    function onSessionUnlocked() { root.unlocks++; }
  }
  Control {
    _commands: ({
      observe: id => LockerService.observeSession(id),
      owner: value => { LockOwnerService.state = value.state; LockOwnerService.secure = value.secure; },
      preview: on => { PanelService.lockScreen = {active: on}; if (on) InputMethodService.enterSecureMode("preview"); else InputMethodService.exitSecureMode("preview"); },
      niri: on => { NiriIpcStatus.isNiriSession = on; },
      state: () => ({hint: LockerService.lockedHintAvailable ? LockerService.locked : null, unlocks: root.unlocks,
                     portal: InhibitPortal.screensaverActive, corners: HotCornersService.unlocked, input: InputMethodService.secureModeActive,
                     seen: typeof LockObservationService === "undefined" ? null : [LockObservationService.snapshot.state, LockObservationService.snapshot.source]})
    })
  }
}
'''
UNITS = r'''
import QtQuick
import Quickshell
import "Helpers/LockObservation.js" as Lock
import "Helpers/LogindLockObservation.js" as Logind

ShellRoot {
  Sequence {
    id: sequence
    steps: [
      {
        name: "projection",
        then: () => {
          const facts = (secure, state, qualified, available, value) => ({managedConfirmed: secure, managedState: state, hintQualified: qualified, hintAvailable: available, hintValue: value});
          const seen = (...args) => { const s = Lock.project(facts(...args)); return [s.active, s.state, s.source]; };
          sequence.equal("a confirmed lock outranks any hint", [seen(true, "engaged", true, true, false), seen(true, "engaged", false, false, false), seen(true, "engaged", true, true, true)],
                         [[true, "locked", "managed"], [true, "locked", "managed"], [true, "locked", "both"]]);
          sequence.equal("a qualified hint reports other lockers", seen(false, "unlocked", true, true, true), [true, "locked", "logind-hint"]);
          sequence.equal("unlocked needs a hint and no lock under way", [seen(false, "unlocked", true, true, false), seen(false, "starting", true, true, false)],
                         [[false, "unlocked", "none"], [false, "unknown", "none"]]);
          sequence.equal("no evidence is unknown", [seen(false, "unlocked", true, false, false), seen(false, "unlocked", false, true, false), seen(false, "unlocked", false, true, true)],
                         [[false, "unknown", "none"], [false, "unknown", "none"], [false, "unknown", "none"]]);
          sequence.equal("the hint counts on niri for a discovered session", [Lock.hintQualified(true, "3"), Lock.hintQualified(true, ""), Lock.hintQualified(false, "3")],
                         [true, false, false]);
          const hold = (...steps) => steps.reduce((held, step) => Lock.holdAfter(held, Lock.project(facts(...step))), Lock.noHold()).held;
          const hinted = [false, "unlocked", true, true, true], lost = [false, "unlocked", true, false, false], open = [false, "unlocked", true, true, false];
          const own = [true, "engaged", true, false, false], fading = [false, "engaged", true, false, false], elsewhere = [false, "unlocked", false, false, false];
          sequence.equal("a lost hint does not end a lock, an unlock does", [hold(hinted), hold(hinted, lost), hold(hinted, lost, open)], [true, true, false]);
          sequence.equal("nor does losing our own confirmation", [hold(own, fading), hold(own, fading, lost)], [true, false]);
          const early = [true, "engaged", true, true, false], both = [true, "engaged", true, true, true], stale = [false, "engaged", true, true, false];
          sequence.equal("a false hint from before our own lock does not end it, one after a true hint does", [hold(early, stale), hold(early, both, stale)], [true, false]);
          const over = Object.assign(facts(...lost), {sessionEnded: true});
          sequence.equal("the end of the session ends it too", Lock.holdAfter(Lock.holdAfter(Lock.noHold(), Lock.project(facts(...hinted))), Lock.project(over)).held, false);
          const other = Object.assign(facts(...lost), {session: "4"});
          sequence.equal("another session does not inherit it", Lock.holdAfter(Lock.holdAfter(Lock.noHold(), Lock.project(facts(...hinted))), Lock.project(other)).held, false);
          // One logind lifetime after another: a new one has witnessed nothing and says false.
          const row = (secure, state, value, witnessed, more) => Object.assign(facts(secure, state, true, value !== null, value === true), {hintWitnessed: witnessed, session: "3"}, more);
          const told = (value, more) => row(false, "unlocked", value, true, more), fresh = more => row(false, "unlocked", false, false, more), gone = row(false, "unlocked", null, false);
          const ownLock = (value, witnessed) => row(true, "engaged", value, witnessed), ownFading = (value, witnessed) => row(false, "engaged", value, witnessed);
          const story = (...rows) => {
            let hold = Lock.noHold();
            return rows.map(now => { const next = Lock.observe(hold, now); hold = next.hold; return next.snapshot.state + (hold.held ? " held" : ""); }).join(", ");
          };
          for (const [name, rows, expected] of [
            ["a lock and its unlock", [fresh(), told(true), told(false)], "unlocked, locked held, unlocked"],
            ["lock, restart, false", [told(true), gone, fresh()], "locked held, unknown held, unknown held"],
            ["a second restart changes nothing", [told(true), gone, fresh(), gone, fresh()], "locked held, unknown held, unknown held, unknown held, unknown held"],
            ["restart while unlocked", [told(true), told(false), gone, fresh()], "locked held, unlocked, unknown, unlocked"],
            ["restart without any lock", [fresh(), gone, fresh()], "unlocked, unknown, unlocked"],
            ["lock, restart, new lock, unlock", [told(true), gone, fresh(), told(true), told(false)], "locked held, unknown held, unknown held, locked held, unlocked"],
            ["the new logind announces the unlock", [told(true), gone, told(false)], "locked held, unknown held, unlocked"],
            ["our own lock over a restart ends through its owner", [ownLock(true, true), ownLock(null, false), ownLock(false, false), ownFading(false, false), fresh()], "locked held, locked held, locked held, unknown held, unlocked"],
            ["our own lock after a foreign one that was lost", [told(true), gone, fresh(), ownLock(false, false), fresh()], "locked held, unknown held, unknown held, locked held, unlocked"],
            ["our own lock before its hint", [fresh(), ownLock(false, false), ownFading(false, false), ownLock(true, true), fresh()], "unlocked, locked held, unknown held, locked held, unlocked"],
            ["the session ends", [told(true), gone, fresh({sessionEnded: true}), fresh()], "locked held, unknown held, unlocked, unlocked"],
            ["another session", [told(true), gone, fresh({session: "4"})], "locked held, unknown held, unlocked"],
            ["not niri any more", [told(true), gone, fresh({hintQualified: false})], "locked held, unknown held, unknown"]])
            sequence.equal(name, story(...rows), expected);
          const doubted = Lock.observe(Lock.observe(Lock.noHold(), told(true)).hold, fresh()).snapshot;
          sequence.equal("a doubted hint is still reported as it is", [doubted.hintAvailable, doubted.hintValue, doubted.hintDoubted], [true, false, true]);
          sequence.equal("only an unproven false is doubted, and only behind a lock", [Lock.hintDoubted(Lock.noHold(), fresh()), Lock.hintDoubted(Lock.observe(Lock.noHold(), told(true)).hold, told(false)), Lock.hintDoubted(Lock.observe(Lock.noHold(), told(true)).hold, gone)], [false, false, false]);
          sequence.equal("nothing is known at first", story(Lock.noFacts()), "unknown");
          sequence.equal("nothing is held without a lock", [hold(lost), hold([false, "starting", true, false, false]), hold(hinted, elsewhere)], [false, false, false]);
        }
      },
      {
        name: "hint samples",
        then: () => {
          const iface = Logind.SESSION_INTERFACE;
          const start = Logind.initial();
          const locked = Logind.signalled(start, iface, {LockedHint: true}, []);
          const open = Logind.signalled(locked, iface, {LockedHint: false}, []);
          sequence.equal("true then false is an unlock", [locked.unlocked, open.unlocked, open.available, open.locked], [false, true, true, false]);
          sequence.check("a first false is not", !Logind.signalled(start, iface, {LockedHint: false}, []).unlocked);
          sequence.equal("other signals say nothing", [Logind.signalled(locked, "org.freedesktop.login1.User", {LockedHint: false}, []), Logind.signalled(locked, iface, {IdleHint: true}, [])], [null, null]);
          const odd = Logind.signalled(locked, iface, {LockedHint: "no"}, []);
          sequence.equal("a malformed value is unknown, not false", [odd.available, odd.unlocked, odd.read], [false, false, true]);
          const dropped = Logind.signalled(locked, iface, {}, ["LockedHint"]);
          sequence.equal("an invalidated value is unknown", [dropped.available, dropped.read], [false, true]);
          sequence.check("a later read can complete the unlock", Logind.answered(dropped, dropped.sequence, true, false).unlocked);
          const readFalse = Logind.answered(start, start.sequence, true, false), readTrue = Logind.answered(start, start.sequence, true, true);
          sequence.equal("a logind knows of a lock by a true value or a change", [start, readFalse, readTrue, Logind.signalled(start, iface, {LockedHint: false}, []), dropped, Logind.answered(dropped, dropped.sequence, true, false), Logind.withdrawn(readFalse, 1)].map(seen => seen.witnessed), [false, false, true, true, true, true, false]);
          sequence.equal("an older read loses to a newer signal", Logind.answered(locked, start.sequence, true, false), null);
          sequence.equal("a failed read is unknown", [Logind.answered(locked, locked.sequence, false, undefined).available, Logind.answered(locked, locked.sequence, false, undefined).unlocked], [false, false]);
        }
      }
    ]
  }
}
'''
LOGIN = 'org.freedesktop.login1'
MANAGER, SESSION = LOGIN + '.Manager', LOGIN + '.Session'
PATH = '/org/freedesktop/login1/session/_3c1'
XML = '''<node>
  <interface name="org.freedesktop.login1.Manager">
    <method name="GetSession"><arg type="s" direction="in"/><arg type="o" direction="out"/></method>
  </interface>
  <interface name="org.freedesktop.DBus.Properties">
    <method name="Get"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
    <method name="GetAll"><arg type="s" direction="in"/><arg type="a{sv}" direction="out"/></method>
  </interface>
</node>'''


class Logind:
    """One logind lifetime. Reads can be held back and answered later."""

    def __init__(self, locked):
        self.locked, self.hold, self.held, self.known = locked, False, [], True
        self.connection = bus.connect()
        manager, properties = Gio.DBusNodeInfo.new_for_xml(XML).interfaces
        self.connection.register_object('/org/freedesktop/login1', manager, self.method, None, None)
        for path in (PATH, '/org/freedesktop/login1'):
            self.connection.register_object(path, properties, self.method, None, None)
        assert bus.own(self.connection, LOGIN) == (1,)

    def method(self, _connection, _sender, _path, _interface, method, arguments, invocation):
        if method == 'GetSession' and not (self.known and arguments.unpack() == ('c1',)):
            invocation.return_dbus_error(LOGIN + '.NoSuchSession', 'fixture session is gone')
        elif method == 'GetSession':
            invocation.return_value(GLib.Variant('(o)', (PATH,)))
        elif method == 'GetAll':
            invocation.return_value(GLib.Variant('(a{sv})', ({'LockedHint': GLib.Variant('b', self.locked)},)))
        elif self.hold:
            self.held.append(invocation)
        else:
            self.answer(invocation, self.locked)

    @staticmethod
    def answer(invocation, locked):
        invocation.return_value(GLib.Variant('(v)', (GLib.Variant('b', locked),)))

    def changed(self, changed, invalidated=(), interface=SESSION):
        if isinstance(changed.get('LockedHint'), GLib.Variant) and changed['LockedHint'].is_of_type(GLib.VariantType('b')):
            self.locked = changed['LockedHint'].unpack()
        self.connection.emit_signal(None, PATH, bus.PROPERTIES, 'PropertiesChanged',
                                    GLib.Variant('(sa{sv}as)', (interface, changed, list(invalidated))))

    def hint(self, locked):
        self.changed({'LockedHint': GLib.Variant('b', locked)})

    def removed(self, session, path):
        self.connection.emit_signal(None, '/org/freedesktop/login1', MANAGER, 'SessionRemoved', GLib.Variant('(so)', (session, path)))

    def stop(self):
        self.connection.close_sync(None)


def drive(work):
    os.environ.pop('XDG_SESSION_ID', None)  # as a shell started by systemd may be
    with bus.Shell(work) as shell:
        def expect(name, **wanted):
            def matches():
                state = shell.fixture('state')
                return isinstance(state, dict) and all(state[key] == value for key, value in wanted.items())
            settled = bus.wait(matches)
            state = shell.fixture('state')
            bus.check(name, settled, dict(actual=state, expected=wanted))

        unlocked = dict(portal=False, corners=True, input=False)
        locked = dict(portal=True, corners=False, input=True)
        shell.fixture('observe', 'c1')
        expect('no logind is unknown', hint=None, seen=['unknown', 'none'], unlocks=0)
        logind = Logind(True)
        expect('logind that starts later is read', hint=True, seen=['locked', 'logind-hint'], unlocks=0, **locked)
        logind.hint(False)
        expect('an unlock is reported once', hint=False, seen=['unlocked', 'none'], unlocks=1, **unlocked)

        logind.hold = True
        logind.changed({}, ['LockedHint'])
        bus.check('an invalidated value is read again', bus.wait(lambda: logind.held))
        expect('and is unknown meanwhile', hint=None, seen=['unknown', 'none'])
        logind.hint(True)
        expect('a newer signal wins', hint=True, **locked)
        logind.hold = False
        for invocation in logind.held:
            logind.answer(invocation, False)
        logind.held = []
        bus.wait(lambda: False, .5)
        expect('the older reply cannot undo it', hint=True, unlocks=1, **locked)
        logind.changed({'LockedHint': GLib.Variant('b', False)}, interface=LOGIN + '.User')
        bus.wait(lambda: False, .3)
        expect('another interface is ignored', hint=True, unlocks=1)
        logind.hint(False)
        logind.hint(True)
        logind.hint(False)
        expect('every unlock in a burst counts', hint=False, unlocks=3)

        logind.hint(True)
        expect('locked again', hint=True)
        logind.hold = True
        logind.changed({'LockedHint': GLib.Variant('s', 'no')})
        bus.wait(lambda: logind.held)
        expect('a malformed value is not an unlock', hint=None, unlocks=3, **locked)
        logind.hold = False
        for invocation in logind.held:
            logind.answer(invocation, True)
        expect('a read restores it', hint=True, unlocks=3)

        logind.stop()
        expect('a lost logind is unknown, not an unlock', hint=None, seen=['unknown', 'none'], unlocks=3, **locked)
        logind = Logind(False)
        expect('a new logind knows nothing about that lock', hint=False, seen=['unknown', 'none'], unlocks=3, **locked)
        logind.hint(True)
        expect('it sees the next lock', hint=True, seen=['locked', 'logind-hint'], unlocks=3, **locked)
        logind.hint(False)
        expect('and can end that one', hint=False, seen=['unlocked', 'none'], unlocks=4, **unlocked)
        logind.stop()
        expect('a logind lost while unlocked is unknown', hint=None, seen=['unknown', 'none'], unlocks=4, **unlocked)
        logind = Logind(False)
        expect('the next one can say unlocked', hint=False, seen=['unlocked', 'none'], unlocks=4, **unlocked)
        shell.fixture('owner', dict(state='engaged(real)', secure=True))
        logind.hint(True)
        expect('our own lock', hint=True, seen=['locked', 'both'], **locked)
        logind.stop()
        logind = Logind(False)
        expect('it is still locked after a restart', hint=False, seen=['locked', 'managed'], unlocks=4, **locked)
        shell.fixture('owner', dict(state='unlocked', secure=False))
        expect('and ends through its owner', hint=False, seen=['unlocked', 'none'], unlocks=4, **unlocked)
        logind.hint(True)
        logind.removed('c9', '/org/freedesktop/login1/session/c9')
        bus.wait(lambda: False, .3)
        expect('another session ending changes nothing', hint=True, unlocks=4)
        logind.known = False
        logind.removed('c1', PATH)
        expect('a session that ended holds nothing', hint=None, seen=['unknown', 'none'], unlocks=4, **unlocked)
        logind.locked, logind.known = False, True
        expect('a replaced session object is no unlock, but its value counts', hint=False, unlocks=4, **unlocked)

        shell.fixture('owner', dict(state='starting', secure=False))
        expect('a lock under way is not reported as unlocked', seen=['unknown', 'none'])
        shell.fixture('owner', dict(state='engaged(real)', secure=True))
        expect('a confirmed lock is reported without the hint', seen=['locked', 'managed'], unlocks=4, **locked)
        shell.fixture('owner', dict(state='engaged(real)', secure=False))
        expect('an older false hint does not end it', hint=False, **locked)
        shell.fixture('owner', dict(state='engaged(real)', secure=True))
        shell.fixture('preview', True)
        shell.fixture('preview', False)
        expect('closing a preview keeps the lock', **locked)
        shell.fixture('owner', dict(state='unlocked', secure=False))
        expect('the end of the lock is no hint event', unlocks=4, **unlocked)
        shell.fixture('preview', True)
        expect('a preview is not a lock', portal=False, corners=False, input=True)
        shell.fixture('preview', False)
        logind.hint(True)
        expect('another locker on niri is reported', **locked)
        shell.fixture('observe', 'c2')
        expect('a lock does not carry over to another session', unlocks=4, **unlocked)
        shell.fixture('observe', 'c1')
        expect('and is seen again on return', hint=True, **locked)
        shell.fixture('niri', False)
        expect('the hint means nothing elsewhere', seen=['unknown', 'none'], **unlocked)
        shell.fixture('owner', dict(state='engaged(real)', secure=True))
        shell.fixture('owner', dict(state='engaged(real)', secure=False))
        expect('losing the confirmation of our own lock opens nothing', seen=['unknown', 'none'], **locked)
        shell.fixture('owner', dict(state='unlocked', secure=False))
        expect('its end does', **unlocked)
        logind.stop()


if __name__ == '__main__':
    if not bus.main({'lock-observation': drive}):
        source = arguments(__doc__)
        finish([run_case('lock-observation-units', source, FILES, STUBS, UNITS),
                bus.run_driver('lock-observation', source, FILES, STUBS, ENTRY, __file__)])
