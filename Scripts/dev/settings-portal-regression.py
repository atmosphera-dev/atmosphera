#!/usr/bin/env python3
"""ReadAll answers only for the namespaces it was asked about (VM, private bus)."""
from gi.repository import Gio, GLib

import session_bus_driver as bus
from session_ownership_support import arguments, finish, run_case


FILES = ('Portals/SettingsPortal.qml', 'Helpers/PortalNamespaceFilters.js')
STUBS = {
    'Commons/Settings.qml': '''pragma Singleton
import QtQuick
QtObject {
  property QtObject data: QtObject {
    property QtObject colorSchemes: QtObject { property bool darkMode: true }
  }
}
''',
    'Commons/AtmoColor.qml': 'pragma Singleton\nimport QtQuick\nQtObject { property color mPrimary: "#ff0000" }\n',
}
ENTRY = r'''
import QtQuick
import Quickshell
import qs.Commons
import qs.Portals

ShellRoot {
  Control {
    _commands: ({dark: on => { Settings.data.colorSchemes.darkMode = on; }})
  }
  Component.onCompleted: SettingsPortal.init()
}
'''
UNITS = r'''
import QtQuick
import Quickshell
import "Helpers/PortalNamespaceFilters.js" as Filters

ShellRoot {
  Sequence {
    id: sequence
    steps: [
      {
        name: "namespace filters",
        then: () => {
          const included = filters => Filters.includesNamespace(filters, "org.freedesktop.appearance");
          sequence.equal("asked for", [[], [""], ["org.freedesktop.appearance"], ["org.freedesktop.*"], ["org.*"], ["org.gnome.*", "org.freedesktop.*"], ["org.gnome", ""]].map(included), Array(7).fill(true));
          sequence.equal("not asked for", [["org.gnome.desktop"], ["org.freedesktop"], ["org.free*"], ["org.freedesktopx.*"], ["org.*.appearance"], ["*.*"], [".*"], ["*"], ["org..*"], ["org.freedesktop.appearance.*"]].map(included), Array(10).fill(false));
        }
      }
    ]
  }
}
'''
ROOT, IFACE = '/org/freedesktop/portal/desktop', 'org.freedesktop.impl.portal.Settings'
APPEARANCE = 'org.freedesktop.appearance'


def drive(work):
    with bus.Shell(work) as shell:
        def read_all(*filters):
            return bus.call(shell.control, bus.FIXTURE, ROOT, IFACE, 'ReadAll', GLib.Variant('(as)', (list(filters),)))

        def read(key):
            return bus.call(shell.control, bus.FIXTURE, ROOT, IFACE, 'ReadOne', GLib.Variant('(ss)', (APPEARANCE, key)))

        everything = ({APPEARANCE: {'color-scheme': 1, 'accent-color': (1.0, 0.0, 0.0)}},)
        for filters in ((), ('',), (APPEARANCE,), ('org.freedesktop.*',), ('org.gnome.*', APPEARANCE)):
            bus.equal(f'asked for with {list(filters)}', read_all(*filters), everything)
        for filters in (('org.gnome.desktop.interface',), ('org.free*',), ('org.gnome.*', 'org.kde.*')):
            bus.equal(f'left out with {list(filters)}', read_all(*filters), ({},))
        bus.equal('a single known key still reads', read('color-scheme'), (1,))
        bus.equal('an unknown key is still an error', read('contrast'), 'org.freedesktop.portal.Error.NotFound')
        signals = []
        shell.control.signal_subscribe(None, IFACE, 'SettingChanged', ROOT, None, Gio.DBusSignalFlags.NONE,
                                       lambda *args: signals.append(args[5].unpack()))
        shell.fixture('dark', False)
        bus.wait(lambda: signals)
        bus.equal('changes are still announced', signals, [(APPEARANCE, 'color-scheme', 2)])


if __name__ == '__main__':
    if not bus.main({'settings-portal': drive}):
        source = arguments(__doc__)
        finish([run_case('portal-namespace-filters', source, FILES, STUBS, UNITS),
                bus.run_driver('settings-portal', source, FILES, STUBS, ENTRY, __file__)])
