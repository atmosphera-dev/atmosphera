#!/usr/bin/env python3
"""Sensor polls and thermal warnings, from sensor files to the notice."""
import json
import os
from pathlib import Path
import signal
import unittest

from service_fixture import probe
from system_stat_fixture import sensor_file, system_stats


PROBE = probe('''
    function begin(inventory: string): void {
      HardwareHealthService.init();
      SystemStatService._parseHwmonInventory(inventory);
      SystemStatService.registerComponent("fixture");
    }
    function warnings(enabled: bool): void { Settings.data.hardwareHealth.thermalWarnings = enabled; }
    function log(enabled: bool): void { Settings.data.hardwareHealth.enableHistoryLog = enabled; }
    function line(): void { HardwareHealthService._writeHistoryLine(); }
    function state(): string {
      return JSON.stringify({
        "polls": probe.polls,
        "values": probe.values,
        "warnings": ToastService.warnings.length,
        "fan": SystemStatService.fanRpm,
        "sensors": SystemStatService.sensors
      });
    }
''', 'import qs.Commons\nimport qs.Services.Hardware\nimport qs.Services.System\nimport qs.Services.UI', '''
  property int polls: 0
  property int values: 0
  Connections {
    target: SystemStatService
    ignoreUnknownSignals: true
    function onSensorsSampled(readings) { probe.polls++; }
    function onSensorsChanged() { probe.values++; }
  }
''')
UNITS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const sensors = [{"id": "a", "chip": "coretemp", "label": "Core 0", "temp": 0}, {"id": "b", "chip": "nvme", "label": "", "temp": 0}];
      const fans = [{"chip": "fan", "rpm": 0}];
      const first = Readings.merge(sensors, fans, "\\nT0=70500\\nT1=-3000\\nF0=1200\\n");
      same("temperatures", first.sensors.map(row => row.temp), [71, -3]);
      same("fans", Readings.fastestFan(first.fans), 1200);
      same("hottest core", Readings.hottestCore(first.sensors), 71);
      const again = Readings.merge(first.sensors, first.fans, "T0=70500\\nT1=-3000\\nF0=1200");
      same("equal values change nothing", again.changed, false);
      same("equal values are still readings", again.readings.map(row => row.valid), [true, true]);
      const partial = Readings.merge(first.sensors, first.fans, "T0=\\nT1=12x\\nF0=1200");
      same("unreadable rows are not valid", partial.readings.map(row => row.valid), [false, false]);
      same("the display keeps the last value", partial.sensors.map(row => row.temp), [71, -3]);
      const found = Readings.parseInventory(["T|/dev/n0|nvme|temp1|84850|x|/h1/temp1_input|Composite", "T|/dev/n1|nvme|temp1|||/h2/temp1_input|a|b", "T|/dev/p|asus|temp1|||/h3/temp1_input|", "T|/dev/p|asus|temp1|||/h4/temp1_input|", "F|/dev/p|asus|fan1|/h3/fan1_input|cpu", "junk"].join("\\n"));
      same("each device has its own sensor", found.sensors.map(row => row.id), ["/dev/n0/nvme:temp1", "/dev/n1/nvme:temp1", "/dev/p/asus:temp1@/h3/temp1_input", "/dev/p/asus:temp1@/h4/temp1_input"]);
      same("limits", [found.sensors[0].crit, found.sensors[0].max, found.sensors[1].crit], [85, 0, 0]);
      same("labels", [found.sensors[0].label, found.sensors[1].label, found.fans[0].label], ["Composite", "a|b", "cpu"]);
      same("paths", [found.sensors[1].tempPath, found.fans[0].rpmPath], ["/h2/temp1_input", "/h3/fan1_input"]);
      same("nothing is known without a worker", Readings.unavailable(first.sensors).map(row => [row.temp, row.valid]), [[71, false], [-3, false]]);
      same("files stay separate arguments", Readings.pollCommand([{"tempPath": "/a b"}], [{"rpmPath": "/c;d"}]).slice(3), ["sh", "1", "/a b", "/c;d"]);

      const options = {"offset": 10, "sustained": 3, "hysteresis": 10, "rateLimit": 1000, "now": 5000};
      const row = (id, temp, valid = true) => ({"id": id, "crit": 100, "temp": temp, "valid": valid});
      let state = {};
      const poll = (readings, now = 5000) => {
        const result = Thermal.evaluate(state, readings, Object.assign({}, options, {"now": now}));
        state = result.state;
        return result.warnings.map(warning => warning.sensor.id);
      };
      same("equal hot polls add up", [poll([row("a", 92)]), poll([row("a", 92)]), poll([row("a", 92)]), poll([row("a", 92)])], [[], [], ["a"], []]);
      poll([row("a", 85)], 9000);
      same("active inside the band", state.a.active, true);
      poll([row("a", 95, false)], 9000);
      same("active while unknown", [state.a.active, state.a.strikes], [true, 0]);
      poll([row("a", 60)], 9000);
      same("rearmed when cool", state.a.active, false);
      poll([row("a", 92)], 9000);
      poll([row("a", 92)], 9000);
      poll([row("a", 92, false)], 9000);
      same("a missing reading breaks the run", [poll([row("a", 92)], 9000), poll([row("a", 92)], 9000), poll([row("a", 92)], 9000)], [[], [], ["a"]]);
      state = {"a": {"strikes": 9, "active": false, "mutedUntil": 6000, "lastWarnedAt": 0}};
      same("muted", poll([row("a", 92)], 5500), []);
      same("no longer muted", poll([row("a", 92)], 6000), ["a"]);
      same("a pause ends the run and keeps the rest", Thermal.interrupted(state).a, {"strikes": 0, "active": true, "mutedUntil": 6000, "lastWarnedAt": 6000});
      return JSON.stringify(failures);
    }
''', 'import "Helpers/SensorReadings.js" as Readings\nimport "Helpers/ThermalWarnings.js" as Thermal')


class ThermalSensors(unittest.TestCase):
    def test_rules(self):
        fixture = system_stats(self)
        fixture.start(UNITS)
        self.assertEqual(json.loads(fixture.call('run')), [])

    def begin(self, fixture, *rows):
        fixture.start(PROBE)
        fixture.state()
        # The service reads the machine's own sensors once; ours come after that.
        fixture.wait(lambda: 'hwmon inventory' in fixture.log.read_text(), 'the first inventory')
        fixture.call('begin', '\n'.join(rows))

    def row(self, path, device='/sys/devices/nvme0', crit=100000):
        return f'T|{device}|nvme|temp1|{crit}||{path}|Composite'

    def test_steady_hot_sensor_warns_once(self):
        fixture = system_stats(self)
        path = sensor_file(fixture, 'temp1', 95000)
        self.begin(fixture, self.row(path))
        fixture.wait(lambda: fixture.state()['sensors'][0]['temp'] == 95, 'the first reading')
        values = fixture.state()['values']
        fixture.wait(lambda: fixture.state()['warnings'] == 1, 'the warning')
        polls = fixture.state()['polls']
        fixture.wait(lambda: fixture.state()['polls'] > polls, 'one more poll')
        state = fixture.state()
        self.assertEqual((state['warnings'], state['values']), (1, values))

    def stop_children(self, fixture, name):
        """Kill the shell's own workers of one kind, and wait until they are gone."""
        parent = fixture.child.pid
        children = Path(f'/proc/{parent}/task/{parent}/children').read_text().split()
        workers = [pid for pid in children if Path(f'/proc/{pid}/comm').read_text().strip().startswith(name)]
        self.assertTrue(workers, f'no {name} worker')
        for pid in workers:
            os.kill(int(pid), signal.SIGKILL)
        fixture.wait(lambda: not any(Path(f'/proc/{pid}').exists() for pid in workers), 'the workers are gone')

    def test_restarted_sensor_worker_reads_again(self):
        fixture = system_stats(self)
        path = sensor_file(fixture, 'temp1', 40000)
        fan = sensor_file(fixture, 'fan1', 900)
        self.begin(fixture, self.row(path), f'F|/sys/devices/fan|nvme|fan1|{fan}|')
        fixture.wait(lambda: fixture.state()['sensors'][0]['temp'] == 40 and fixture.state()['fan'] == 900, 'the first readings')
        self.stop_children(fixture, 'sh')
        sensor_file(fixture, 'temp1', 55000)
        fixture.wait(lambda: fixture.state()['sensors'][0]['temp'] == 55, 'a reading from the restarted worker')

    def test_restarted_logger_writes_again(self):
        fixture = system_stats(self)
        path = sensor_file(fixture, 'temp1', 40000)
        self.begin(fixture, self.row(path))
        fixture.call('log', True)
        fixture.call('line')
        fixture.wait(lambda: len(fixture.lines('cache/thermal-history.log')) == 1, 'the first line')
        self.stop_children(fixture, 'python')
        fixture.call('line')
        fixture.wait(lambda: len(fixture.lines('cache/thermal-history.log')) == 2, 'a line from the restarted logger')

    def test_two_drives_warn_separately(self):
        fixture = system_stats(self)
        first = sensor_file(fixture, 'first', 95000)
        second = sensor_file(fixture, 'second', 95000)
        self.begin(fixture, self.row(first), self.row(second, '/sys/devices/nvme1'))
        fixture.wait(lambda: fixture.state()['warnings'] == 2, 'a warning for each drive')
        self.assertEqual(len({row['id'] for row in fixture.state()['sensors']}), 2)

    def test_inventory_names_the_device(self):
        fixture = system_stats(self)
        sensor_file(fixture, 'hwmon3/temp1_input', 40000)
        sensor_file(fixture, 'hwmon3/name', 'nvme')
        sensor_file(fixture, 'hwmon4/temp1_input', 41000)
        sensor_file(fixture, 'hwmon4/name', 'nvme')
        root = fixture.work / 'sensors'
        (root / 'drive').mkdir()
        (root / 'hwmon3/device').symlink_to(root / 'drive')
        service = fixture.shell / 'Services/System/SystemStatService.qml'
        service.write_text(service.read_text().replace('/sys/class/hwmon/hwmon*', f'{root}/hwmon*'))
        fixture.start(PROBE)
        sensors = fixture.wait(lambda: fixture.state()['sensors'], 'the inventory')
        self.assertEqual([row['id'] for row in sensors], [f'{root}/drive/nvme:temp1', f'{root}/hwmon4/nvme:temp1'])


if __name__ == '__main__':
    unittest.main()
