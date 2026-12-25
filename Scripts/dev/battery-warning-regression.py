#!/usr/bin/env python3
"""Battery warnings: one per range, and only a warning that was sent counts."""
import json
import unittest

from service_fixture import probe, service_fixture, singleton


SETTINGS = '''property QtObject data: QtObject {
  property QtObject notifications: QtObject { property bool enableBatteryToast: true }
  property QtObject systemMonitor: QtObject {
    property real batteryWarningThreshold: 20
    property real batteryCriticalThreshold: 5
  }
}'''
SERVICE_PROBE = probe('''
    function allow(shown: bool): void { Settings.data.notifications.enableBatteryToast = shown; }
    // One change of a battery, handled the way its signals are.
    function reading(path: string, percent: int, state: string): string {
      ToastService.sent = [];
      BatteryService.checkDevice({
        "nativePath": path,
        "type": UPowerDeviceType.Battery,
        "isPresent": true,
        "ready": true,
        "percentage": percent / 100,
        "state": UPowerDeviceState[state]
      });
      return JSON.stringify(ToastService.sent);
    }
''', '''import Quickshell.Services.UPower
import qs.Commons
import qs.Services.Hardware
import qs.Services.UI''')
UNITS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const both = {"low": true, "critical": true};
      const none = {"low": false, "critical": false};
      same("first reading", Warnings.afterReading(undefined, 3, false, false, 20, 5), none);
      same("still critical", Warnings.afterReading(both, 5, false, false, 20, 5), both);
      same("left critical", Warnings.afterReading(both, 6, false, false, 20, 5), {"low": true, "critical": false});
      same("at the warning level", Warnings.afterReading(both, 20, false, false, 20, 5).low, true);
      same("above it", Warnings.afterReading(both, 21, false, false, 20, 5), none);
      same("charging", Warnings.afterReading(both, 3, true, false, 20, 5), none);
      same("charged", Warnings.afterReading(both, 3, false, true, 20, 5), none);
      const before = {"low": true, "critical": false};
      same("record", Warnings.record(before, "critical"), both);
      same("the old record stays as it was", before, {"low": true, "critical": false});
      return JSON.stringify(failures);
    }
''', 'import "Helpers/BatteryWarnings.js" as Warnings')
LOW = [['toast.battery.low', 'toast.battery.low-desc', 'battery-charging-2', 6000]]
CRITICAL = [['toast.battery.critical', 'toast.battery.critical-desc', 'battery-exclamation', 6000]]


class BatteryWarnings(unittest.TestCase):
    def fixture(self):
        context = service_fixture('battery')
        fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return fixture

    def started(self):
        self.shell = fixture = self.fixture()
        fixture.copy('Services/Hardware/BatteryService.qml')
        fixture.write('Commons/Settings.qml', singleton(SETTINGS))
        fixture.write('Services/Networking/BluetoothService.qml', singleton('property var devices: null'))
        fixture.write('Services/UI/ToastService.qml', singleton('''property var sent: []
function showNotice(...notice) { sent.push(notice); }'''))
        fixture.start(SERVICE_PROBE)

    def reading(self, percent, state='Discharging', path='/battery/one'):
        return json.loads(self.shell.call('reading', path, percent, state))

    def allow(self, shown):
        self.shell.call('allow', str(shown).lower())

    def test_a_warning_held_back_by_the_setting_is_still_due(self):
        self.started()
        for percent, expected in ((15, LOW), (4, CRITICAL)):
            with self.subTest(percent=percent):
                self.allow(False)
                self.assertEqual(self.reading(percent), [])
                self.allow(True)
                self.assertEqual(self.reading(percent - 1), expected)
                self.assertEqual(self.reading(percent - 2), [])

    def test_a_held_back_warning_ends_with_its_cause(self):
        self.started()
        self.allow(False)
        self.assertEqual(self.reading(15), [])
        self.allow(True)
        self.assertEqual(self.reading(15, 'Charging'), [])
        self.assertEqual(self.reading(30), [])
        self.assertEqual(self.reading(15), LOW)

    def test_each_range_warns_once_until_the_battery_recovers(self):
        self.started()
        self.assertEqual([self.reading(percent) for percent in (21, 20, 19, 5, 4)], [[], LOW, [], CRITICAL, []])
        self.assertEqual([self.reading(percent) for percent in (6, 5)], [[], CRITICAL])
        self.assertEqual(self.reading(10, 'Charging'), [])
        self.assertEqual([self.reading(percent) for percent in (10, 9)], [LOW, []])

    def test_each_battery_has_its_own_warnings(self):
        self.started()
        self.assertEqual(self.reading(15), LOW)
        self.assertEqual(self.reading(15, path='/battery/two'), LOW)
        self.assertEqual(self.reading(14, path='/battery/two'), [])

    def test_the_rules(self):
        fixture = self.fixture()
        fixture.start(UNITS)
        self.assertEqual(json.loads(fixture.call('run')), [])


if __name__ == '__main__':
    unittest.main()
