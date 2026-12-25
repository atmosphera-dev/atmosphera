#!/usr/bin/env python3
"""Power profiles follow a controlled daemon on a private bus (VM)."""
from gi.repository import Gio, GLib

import session_bus_driver as bus
from session_ownership_support import arguments, finish, run_case


FILES = ('Services/Power/PowerProfileService.qml', 'Services/Power/PowerProfileProvider.qml', 'Helpers/PowerProfileChoices.js',
         'Helpers/DBusInterfaceRecord.qml', 'Helpers/DBusReadRetry.qml')
STUBS = {
    'Commons/I18n.qml': 'pragma Singleton\nimport QtQuick\nQtObject { function tr(key, values) { return values?.profile ?? key; } }\n',
    'Services/UI/ToastService.qml': 'pragma Singleton\nimport QtQuick\nQtObject {\n'
        '  property var notices: []\n  function showNotice(title) { notices = notices.concat([title]); }\n}\n',
}
ENTRY = r'''
import QtQuick
import Quickshell
import qs.Services.Power
import qs.Services.UI

ShellRoot {
  id: root
  property var results: []
  Control {
    _commands: ({
      state: () => ({available: PowerProfileService.available, choices: PowerProfileService.supportedProfiles, profile: PowerProfileService.profile,
                     name: PowerProfileService.getName(), toasts: ToastService.notices, results: root.results}),
      set: value => PowerProfileService.setProfile(value, result => root.results = root.results.concat([result.ok])),
      cycle: count => { for (let i = 0; i < Math.abs(count); i++) count > 0 ? PowerProfileService.cycleProfile() : PowerProfileService.cycleProfileReverse(); }
    })
  }
  Component.onCompleted: PowerProfileService.init()
}
'''
UNITS = r'''
import QtQuick
import Quickshell
import Quickshell.Services.UPower
import "Helpers/PowerProfileChoices.js" as Choices

ShellRoot {
  Sequence {
    id: sequence
    steps: [
      {
        name: "profile choices",
        then: () => {
          const offered = names => Choices.supported(names.map(name => ({Profile: name})));
          sequence.equal("values match the native enum", Choices.KNOWN.map(p => p.value), [PowerProfile.PowerSaver, PowerProfile.Balanced, PowerProfile.Performance]);
          sequence.equal("offers are ordered, known and unique", [offered(["performance", "balanced", "power-saver"]), offered(["balanced", "turbo", "balanced", "power-saver"]), offered([]), Choices.supported(undefined), Choices.supported([null, {}])],
                         [[0, 1, 2], [0, 1], [], [], []]);
          const walk = (choices, from, offset) => { const seen = []; let at = from; for (let i = 0; i < 3; i++) seen.push(at = Choices.step(choices, at, offset)); return seen; };
          sequence.equal("three profiles cycle both ways", [walk([0, 1, 2], 1, 1), walk([0, 1, 2], 1, -1)], [[2, 0, 1], [0, 2, 1]]);
          sequence.equal("two profiles alternate", [walk([0, 1], 1, 1), walk([0, 1], 1, -1)], [[0, 1, 0], [0, 1, 0]]);
          sequence.equal("nowhere to go", [Choices.step([1], 1, 1), Choices.step([], -1, 1), Choices.step([0, 1], -1, 1), Choices.step([0, 1], 2, 1)], [-1, -1, -1, -1]);
          sequence.equal("names round trip and unknown ones do not", [Choices.KNOWN.every(p => Choices.fromWire(Choices.toWire(p.value)) === p.value && Choices.fromKey(Choices.toKey(p.value)) === p.value),
                                                                    Choices.fromWire("turbo"), Choices.fromKey("turbo"), Choices.toWire(-1), Choices.toKey(7)], [true, -1, -1, "", ""]);
        }
      }
    ]
  }
}
'''
RECORD_UNITS = r'''
import QtQuick
import Quickshell
import "Helpers" as Helpers

ShellRoot {
  id: root
  property var results: []
  Helpers.DBusInterfaceRecord {
    id: plain
    owner: "app.atmosphera.Nobody"
    path: "/"
    iface: "app.atmosphera.Plain"
    fields: ["Level"]
    autoSeed: false
  }
  Helpers.DBusInterfaceRecord {
    id: custom
    owner: "app.atmosphera.Nobody"
    path: "/"
    iface: "app.atmosphera.Custom"
    fields: ["Level"]
    autoSeed: false
    label: "Fixture"
    normalize: (name, value) => name + "=" + value
  }
  Sequence {
    id: sequence
    steps: [
      {
        name: "shared interface record",
        then: () => {
          for (const record of [plain, custom])
            record.apply({Level: 3, Other: 4});
          sequence.equal("keeps its own fields, normalized by the user of the record", [plain.facts, custom.facts], [{Level: 3}, {Level: "Level=3"}]);
          for (const record of [plain, custom]) {
            record.retire();
            record.invoke("Anything", [], result => root.results.push(result.error));
          }
          sequence.equal("a retired record names its peer and keeps nothing", [root.results, plain.facts, custom.facts],
                         [["app.atmosphera.Plain owner unavailable", "Fixture owner unavailable"], {}, {}]);
        }
      }
    ]
  }
}
'''
NAME, PATH = 'org.freedesktop.UPower.PowerProfiles', '/org/freedesktop/UPower/PowerProfiles'
XML = '''<node><interface name="org.freedesktop.DBus.Properties">
  <method name="Get"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
  <method name="GetAll"><arg type="s" direction="in"/><arg type="a{sv}" direction="out"/></method>
  <method name="Set"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/></method>
</interface></node>'''
SAVER, BALANCED, PERFORMANCE = 0, 1, 2
WIRE = ['power-saver', 'balanced', 'performance']


class Daemon:
    """One daemon lifetime that can refuse, ignore or hold back a selection."""

    def __init__(self, profiles, active):
        self.profiles, self.active, self.policy = list(profiles), active, 'accept'
        self.sets, self.held = [], []
        self.connection = bus.connect()
        self.connection.register_object(PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], self.method, None, None)
        assert bus.own(self.connection, NAME) == (1,)

    def properties(self):
        return {'ActiveProfile': GLib.Variant('s', self.active),
                'Profiles': GLib.Variant('aa{sv}', [{'Profile': GLib.Variant('s', name), 'Driver': GLib.Variant('s', 'fixture')}
                                                    for name in self.profiles]),
                'PerformanceDegraded': GLib.Variant('s', ''), 'ActiveProfileHolds': GLib.Variant('aa{sv}', [])}

    def method(self, _connection, _sender, _path, _interface, method, arguments, invocation):
        values = arguments.unpack()
        if method == 'GetAll':
            invocation.return_value(GLib.Variant('(a{sv})', (self.properties(),)))
        elif method == 'Get':
            invocation.return_value(GLib.Variant('(v)', (self.properties()[values[1]],)))
        else:
            self.sets.append((values[2], arguments.get_child_value(2).get_variant().get_type_string()))
            if self.policy == 'hold':
                self.held.append((values[2], invocation))
            else:
                self.settle(values[2], invocation)

    def settle(self, name, invocation):
        if self.policy == 'refuse':
            invocation.return_dbus_error('org.freedesktop.DBus.Error.AccessDenied', 'fixture refusal')
            return
        if self.policy != 'ignore':
            self.change(active=name)
        invocation.return_value(None)

    def release(self):
        self.policy, held, self.held = 'accept', self.held, []
        for name, invocation in held:
            self.settle(name, invocation)

    def change(self, active=None, profiles=None):
        self.active = active or self.active
        self.profiles = profiles or self.profiles
        changed = {key: self.properties()[key] for key, value in (('ActiveProfile', active), ('Profiles', profiles)) if value}
        self.connection.emit_signal(None, PATH, bus.PROPERTIES, 'PropertiesChanged', GLib.Variant('(sa{sv}as)', (NAME, changed, [])))

    def stop(self):
        self.connection.close_sync(None)


def drive(work):
    with bus.Shell(work) as shell:
        def expect(name, /, **wanted):
            def matches():
                state = shell.fixture('state')
                return isinstance(state, dict) and all(state[key] == value for key, value in wanted.items())
            settled = bus.wait(matches)
            bus.check(name, settled, dict(actual=shell.fixture('state'), expected=wanted))

        expect('no daemon, no controls', available=False)
        bus.equal('and nothing to select', shell.fixture('set', BALANCED), False)
        daemon = Daemon(WIRE[:2], 'balanced')
        expect('two profiles are enough', available=True, choices=[SAVER, BALANCED], profile=BALANCED, name='Balanced', toasts=[])
        bus.equal('a profile it lacks is refused', shell.fixture('set', PERFORMANCE), False)
        shell.fixture('cycle', 1)
        expect('a two-profile cycle selects the other one', profile=SAVER, toasts=['Power saver'])
        shell.fixture('cycle', -1)
        expect('and back', profile=BALANCED, toasts=['Power saver', 'Balanced'])
        bus.equal('the daemon was asked for strings', daemon.sets, [('power-saver', 's'), ('balanced', 's')])

        daemon.change(profiles=list(reversed(WIRE)))
        expect('a new profile appears in order', choices=[SAVER, BALANCED, PERFORMANCE])
        daemon.policy = 'hold'
        shell.fixture('cycle', 2)
        bus.wait(lambda: daemon.held)
        expect('a pending request is not shown as done', profile=BALANCED)
        daemon.release()
        expect('two quick clicks move two steps', profile=SAVER)

        daemon.policy = 'refuse'
        shell.fixture('set', PERFORMANCE)
        expect('a refusal keeps the real profile', profile=SAVER, results=[False])
        daemon.policy = 'ignore'
        shell.fixture('set', PERFORMANCE)
        expect('an accepted call that changes nothing is a failure', profile=SAVER, results=[False, False])
        daemon.policy = 'accept'
        shell.fixture('set', PERFORMANCE)
        expect('and later requests still work', profile=PERFORMANCE, results=[False, False, True])
        daemon.change(active='turbo')
        expect('an unknown profile is not called balanced', available=False, profile=-1, name='Unknown')
        daemon.change(active='balanced')
        expect('a known one brings the controls back', available=True, profile=BALANCED)

        daemon.policy = 'hold'
        shell.fixture('set', SAVER)
        shell.fixture('set', PERFORMANCE)
        bus.wait(lambda: daemon.held)
        toasts = shell.fixture('state')['toasts']
        daemon.stop()
        expect('a lost daemon ends its requests', available=False, results=[False, False, True, False, False])
        daemon = Daemon(WIRE, 'performance')
        expect('a new daemon starts afresh', available=True, profile=PERFORMANCE, toasts=toasts)
        bus.equal('without inheriting requests', daemon.sets, [])
        daemon.stop()


if __name__ == '__main__':
    if not bus.main({'power-profiles': drive}):
        source = arguments(__doc__)
        finish([run_case('power-profile-choices', source, FILES, STUBS, UNITS),
                run_case('interface-record', source, FILES, STUBS, RECORD_UNITS),
                bus.run_driver('power-profiles', source, FILES, STUBS, ENTRY, __file__)])
