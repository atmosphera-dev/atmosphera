#!/usr/bin/env python3
"""Sensor polls, thermal warnings and the thermal history, from sensor files to the notice and the log."""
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
    }
    function display(shown: bool): void {
      if (shown)
        SystemStatService.registerComponent("fixture");
      else
        SystemStatService.unregisterComponent("fixture");
    }
    function cover(by: string): void {
      PanelService.lockScreen = {"active": by === "preview"};
      LockOwnerService.secure = by === "own lock";
      LockOwnerService.state = by === "own lock" ? "engaged" : "unlocked";
      LockerService.lockedHint = by === "lost evidence" ? null : by === "other lock";
      LockerService.lockedHintSample = by === "lost evidence" ? null : {"locked": by === "other lock", "witnessed": by !== "new logind"};
    }
    function cpu(directory: string): void {
      SystemStatService.cpuTempSensorName = "k10temp";
      SystemStatService.cpuTempHwmonPath = directory;
    }
    function warnings(enabled: bool): void { Settings.data.hardwareHealth.thermalWarnings = enabled; }
    function log(enabled: bool): void { Settings.data.hardwareHealth.enableHistoryLog = enabled; }
    function line(): void { HardwareHealthService._writeHistoryLine(); }
    function battery(percent: int): void {
      BatteryService.batteryReady = true;
      BatteryService.batteryPercentage = percent;
    }
    function state(): string {
      return JSON.stringify({
        "polls": probe.polls,
        "values": probe.values,
        "warnings": ToastService.warnings.length,
        "fan": SystemStatService.fanRpm,
        "cpuTemp": SystemStatService.cpuTemp,
        "graphs": [SystemStatService.cpuHistory, SystemStatService.cpuTempHistory, SystemStatService.memHistory],
        "reads": [SystemStatService.shouldRun, SystemStatService.shouldReadHistory, SystemStatService.shouldReadSensors],
        "sensors": SystemStatService.sensors
      });
    }
''', 'import qs.Commons\nimport qs.Services.Hardware\nimport qs.Services.Locker\nimport qs.Services.System\nimport qs.Services.UI', '''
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
      same("fans have readings of their own", [first.fanReadings, partial.fanReadings, Readings.merge(first.sensors, first.fans, "T0=1").fanReadings].map(rows => rows.map(row => [row.rpm, row.valid])), [[[1200, true]], [[1200, true]], [[1200, false]]]);
      const core = (temp, valid) => ({"chip": "coretemp", "label": "Core 0", "temp": temp, "valid": valid});
      same("the hottest core that was read", [[core(60, true), core(90, false)], [core(90, false)], []].map(Readings.hottestReading), [60, null, null]);
      const fan = (rpm, valid) => ({"rpm": rpm, "valid": valid});
      same("the fastest fan that was read", [[fan(900, true), fan(2000, false)], [fan(0, true)], [fan(900, false)], []].map(Readings.fastestReading), [900, 0, null, 0]);
      same("files stay separate arguments", Readings.pollCommand([{"tempPath": "/a b"}], [{"rpmPath": "/c;d"}]).slice(3), ["sh", "1", "/a b", "/c;d"]);

      const options = {"offset": 10, "sustained": 3, "hysteresis": 10, "rateLimit": 1000, "now": 5000};
      const row = (id, temp, valid = true) => ({"id": id, "crit": 100, "temp": temp, "valid": valid});
      let state = {};
      let withheld = [];
      const poll = (readings, now = 5000, lock = "unlocked") => {
        const result = Thermal.evaluate(state, readings, Object.assign({}, options, {"now": now, "lock": lock}));
        state = result.state;
        withheld = (result.withheld ?? []).map(warning => warning.sensor.id);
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
      same("a pause ends the run and keeps the rest", Thermal.interrupted(state).a, {"strikes": 0, "active": true, "pending": false, "mutedUntil": 6000, "lastWarnedAt": 6000});

      const unseen = (...temps) => temps.map(temp => [poll([row("a", temp, temp > 0)], 5000, "locked"), withheld]);
      state = {};
      same("nobody sees it: pending once, no warning", unseen(92, 92, 92, 92), [[[], []], [[], []], [[], ["a"]], [[], []]]);
      same("not counted as given", [state.a.pending, state.a.active, state.a.lastWarnedAt], [true, false, 0]);
      same("seen while still hot: given once", [poll([row("a", 92)]), poll([row("a", 92)]), state.a.pending], [["a"], [], false]);
      for (const [name, temp] of [["cooled down", 60], ["just below the threshold", 89], ["unreadable", 0]]) {
        state = {};
        unseen(92, 92, 92, temp);
        same(name + ": dropped", [state.a.pending, poll([row("a", 92)])], [false, []]);
      }
      state = {};
      unseen(92, 92, 92);
      same("one warning per sensor", poll([row("a", 92), row("b", 92)]), ["a"]);
      state = {"a": {"strikes": 9, "active": false, "mutedUntil": 6000, "lastWarnedAt": 0}};
      same("a muted sensor has nothing pending", [unseen(92), state.a.pending], [[[[], []]], false]);
      state = {"a": {"strikes": 9, "active": true, "mutedUntil": 0, "lastWarnedAt": 0}};
      same("one already given isn't repeated", [unseen(92), poll([row("a", 92)])], [[[[], []]], []]);
      state = {};
      unseen(92, 92, 92);
      same("a pause drops it", Thermal.interrupted(state).a.pending, false);

      const unsure = (...temps) => temps.map(temp => poll([row("a", temp, temp > 0)], 5000, "unknown"));
      const settled = (temp = 92, now = 5000) => [poll([row("a", temp)], now), state.a.pending];
      state = {};
      same("not known if locked: given once", unsure(92, 92, 92, 92), [[], [], ["a"], []]);
      same("and still pending", [state.a.active, state.a.pending], [true, true]);
      same("unlocked for sure: given again, once", [settled(), settled()], [[["a"], false], [[], false]]);
      state = {};
      unsure(92, 92, 92);
      same("a lock seen afterwards holds nothing back", [unseen(92, 92), settled()], [[[[], []], [[], []]], [["a"], false]]);
      state = {};
      unseen(92, 92, 92);
      same("held back by a lock that is lost: given, and still pending", [unsure(92, 92), state.a.pending], [[["a"], []], true]);
      state = {};
      unsure(92, 92, 92, 60);
      same("cooled down: dropped", [state.a.pending, settled()], [false, [[], false]]);
      for (const [name, temp] of [["just below the threshold", 89], ["unreadable", 0]]) {
        state = {};
        unsure(92, 92, 92, temp);
        same(name + ": owed until it is hot again for long enough", [settled(), settled(), settled()], [[[], true], [[], true], [["a"], false]]);
      }
      state = {};
      unsure(92, 92, 92);
      state = Thermal.muted(state, "a", 6000);
      same("muted by someone who saw it", [state.a.mutedUntil, state.a.pending, settled(92, 9000)], [6000, false, [[], false]]);
      same("muting leaves the other sensors alone", Thermal.muted({"b": 1}, "a", 6000), {"b": 1, "a": {"mutedUntil": 6000, "pending": false}});
      const owed = entry => Thermal.isOwed(Object.assign({"strikes": 3, "active": true, "pending": true, "mutedUntil": 0}, entry), options);
      same("owed", [{}, {"strikes": 2}, {"active": false}, {"pending": false}, {"mutedUntil": 5001}].map(owed), [true, false, false, false, false]);
      const due = entry => Thermal.isDue(Object.assign({"strikes": 3, "active": false, "mutedUntil": 0, "lastWarnedAt": 0}, entry), options);
      same("due", [{}, {"strikes": 2}, {"active": true}, {"mutedUntil": 5001}, {"lastWarnedAt": 4001}].map(due), [true, false, false, false, false]);

      const time = new Date(Date.UTC(2026, 11, 25));
      const written = (seen, battery) => History.line(time, seen, battery).replace("2026-12-25T00:00:00.000Z ", "");
      const all = History.withLoad(History.withSensors(History.withCpu(History.nothing(), 50), 61, 900), 0.25);
      same("a full line", written(all, {"percentage": 79.6, "pluggedIn": true}), "pkg=50 hottest=61 fan=900 load=0.25 ac=1 bat=80");
      same("what was not read is empty", written(History.nothing(), null), "pkg= hottest= fan= load= ac= bat=");
      same("a failed read is not zero degrees", [0, NaN].map(value => written(History.withCpu(all, value), null)), ["pkg= hottest=61 fan=900 load=0.25 ac= bat=", "pkg= hottest=61 fan=900 load=0.25 ac= bat="]);
      same("an unreadable load is empty, an idle one is not", [NaN, 0].map(value => History.withLoad(all, value).load), [null, 0]);
      same("without cores the CPU is the hottest", written(History.withSensors(all, null, null), null), "pkg=50 hottest=50 fan= load=0.25 ac= bat=");
      return JSON.stringify(failures);
    }
''', 'import "Helpers/SensorReadings.js" as Readings\nimport "Helpers/ThermalHistory.js" as History\nimport "Helpers/ThermalWarnings.js" as Thermal')


class ThermalSensors(unittest.TestCase):
    def test_rules(self):
        fixture = system_stats(self)
        fixture.start(UNITS)
        self.assertEqual(json.loads(fixture.call('run')), [])

    def begin(self, fixture, *rows, shown=True):
        fixture.start(PROBE)
        fixture.state()
        # The service looks for the machine's own sensors once; ours come after that.
        fixture.wait(lambda: 'hwmon inventory' in fixture.log.read_text(), 'the first inventory')
        fixture.wait(lambda: any(end in fixture.log.read_text() for end in ('CPU thermal', 'No supported temperature sensor')),
                     'the end of the search for a CPU sensor')
        fixture.call('begin', '\n'.join(rows))
        if shown:
            fixture.call('display', True)

    def polled(self, fixture, times=2):
        """Wait until the sensors were read again."""
        seen = fixture.state()['polls']
        fixture.wait(lambda: fixture.state()['polls'] >= seen + times, 'more sensor polls')

    def written(self, fixture):
        """The fields of one new history line, as the log file has them."""
        before = len(fixture.lines('cache/thermal-history.log'))
        fixture.call('line')
        fixture.wait(lambda: len(fixture.lines('cache/thermal-history.log')) == before + 1, 'a new history line')
        fields = fixture.lines('cache/thermal-history.log')[-1].split()[1:]
        return dict(field.split('=', 1) for field in fields)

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

    def workers(self, fixture, name):
        """The shell's own children of one kind."""
        parent = fixture.child.pid
        found = []
        for pid in Path(f'/proc/{parent}/task/{parent}/children').read_text().split():
            try:
                if Path(f'/proc/{pid}/comm').read_text().strip().startswith(name):
                    found.append(pid)
            except (FileNotFoundError, ProcessLookupError):
                pass  # It exited while we looked.
        return found

    def stop_children(self, fixture, name):
        """Kill the shell's own workers of one kind, and wait until they are gone."""
        workers = self.workers(fixture, name)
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

    def test_history_switched_off_and_on_loses_no_line(self):
        fixture = system_stats(self)
        self.begin(fixture, self.row(sensor_file(fixture, 'temp1', 40000)))
        fixture.call('log', True)
        self.written(fixture)
        logger, = self.workers(fixture, 'python')
        # Held still, it can't end between the two switches.
        os.kill(int(logger), signal.SIGSTOP)
        fixture.call('battery', 11)
        fixture.call('line')
        fixture.call('log', False)
        fixture.call('log', True)
        fixture.call('battery', 22)
        fixture.call('line')
        # Marks the lines that the service's own timer may add.
        fixture.call('battery', 33)
        os.kill(int(logger), signal.SIGCONT)
        fixture.wait(lambda: len(fixture.lines('cache/thermal-history.log')) >= 3, 'two more lines')
        marks = [line.split('bat=')[1] for line in fixture.lines('cache/thermal-history.log')]
        self.assertEqual(marks[:3], ['', '11', '22'], 'the line before and the line after')
        fixture.wait(lambda: self.workers(fixture, 'python') not in ([], [logger]), 'a logger for the next line')
        self.assertEqual(len(self.workers(fixture, 'python')), 1)

    def test_warnings_need_nothing_on_screen(self):
        for cover in ('nothing', 'preview'):
            with self.subTest(cover=cover):
                fixture = system_stats(self)
                path = sensor_file(fixture, 'temp1', 95000)
                self.begin(fixture, self.row(path), shown=False)
                fixture.call('cover', cover)
                if cover != 'nothing':
                    fixture.call('display', True)
                graphs = fixture.state()['graphs']
                fixture.wait(lambda: fixture.state()['warnings'] == 1, 'the warning')
                state = fixture.state()
                self.assertEqual((state['reads'], state['graphs']), ([False, False, True], graphs), 'only the sensors are read')

    def warned_behind_a_lock(self, cover):
        """A shell whose sensor became hot while it was locked, without anything on screen."""
        fixture = system_stats(self)
        self.sensor = sensor_file(fixture, 'temp1', 95000)
        self.begin(fixture, self.row(self.sensor), shown=False)
        fixture.call('cover', cover)
        self.assertEqual(fixture.state()['warnings'], 0, 'it was locked too late for this test')
        fixture.wait(lambda: 'shown after the unlock' in fixture.log.read_text(), 'the warning in the log')
        self.polled(fixture)
        self.assertEqual((fixture.state()['warnings'], fixture.state()['reads']), (0, [False, False, True]))
        self.assertEqual(fixture.log.read_text().count('shown after the unlock'), 1)
        return fixture

    def test_a_warning_waits_for_the_unlock(self):
        for cover in ('own lock', 'other lock'):
            with self.subTest(cover=cover):
                fixture = self.warned_behind_a_lock(cover)
                fixture.call('cover', 'nothing')
                fixture.wait(lambda: fixture.state()['warnings'] == 1, 'the warning')
                self.polled(fixture)
                self.assertEqual(fixture.state()['warnings'], 1)

    def test_a_warning_without_evidence_is_repeated_after_the_unlock(self):
        fixture = system_stats(self)
        self.begin(fixture, self.row(sensor_file(fixture, 'temp1', 95000)), shown=False)
        fixture.call('cover', 'other lock')
        fixture.call('cover', 'lost evidence')
        fixture.wait(lambda: fixture.state()['warnings'] == 1, 'the warning')
        self.polled(fixture)
        self.assertEqual(fixture.state()['warnings'], 1, 'it is given once while the lock is unknown')
        fixture.call('cover', 'nothing')
        fixture.wait(lambda: fixture.state()['warnings'] == 2, 'the warning for whoever unlocked')
        self.polled(fixture)
        self.assertEqual(fixture.state()['warnings'], 2)

    def test_a_restarted_logind_settles_no_warning(self):
        fixture = self.warned_behind_a_lock('other lock')
        fixture.call('cover', 'lost evidence')
        fixture.wait(lambda: fixture.state()['warnings'] == 1, 'the warning')
        fixture.call('cover', 'new logind')
        self.polled(fixture)
        self.assertEqual(fixture.state()['warnings'], 1, 'its false is no unlock')
        fixture.call('cover', 'other lock')
        fixture.call('cover', 'nothing')
        fixture.wait(lambda: fixture.state()['warnings'] == 2, 'the warning after a real unlock')

    def test_a_warning_is_dropped_when_it_cools_behind_the_lock(self):
        fixture = self.warned_behind_a_lock('other lock')
        sensor_file(fixture, 'temp1', 40000)
        fixture.wait(lambda: fixture.state()['sensors'][0]['temp'] == 40, 'the cooler reading')
        fixture.call('cover', 'nothing')
        self.polled(fixture)
        self.assertEqual(fixture.state()['warnings'], 0)

    def goes_on(self, fixture, what):
        self.assertEqual(fixture.state()['reads'], [True, True, True], what)
        graphs = fixture.state()['graphs']
        fixture.wait(lambda: fixture.state()['graphs'] != graphs, f'new values {what}')

    def test_a_lock_pauses_what_is_on_screen(self):
        fixture = system_stats(self)
        self.begin(fixture, self.row(sensor_file(fixture, 'temp1', 40000)))
        for cover in ('preview', 'own lock', 'other lock'):
            fixture.call('cover', cover)
            self.assertEqual(fixture.state()['reads'], [False, False, True], cover)
            self.polled(fixture, times=1)
            fixture.call('cover', 'nothing')
            self.goes_on(fixture, f'after the {cover}')

    def test_a_lock_nobody_sees_any_more_pauses_nothing(self):
        fixture = system_stats(self)
        self.begin(fixture, self.row(sensor_file(fixture, 'temp1', 40000)))
        fixture.call('cover', 'other lock')
        self.assertEqual(fixture.state()['reads'], [False, False, True], 'locked')
        # The unlock may have happened meanwhile, so what is visible has to go on.
        fixture.call('cover', 'lost evidence')
        self.goes_on(fixture, 'without evidence')

    def test_nothing_is_read_for_nobody(self):
        fixture = system_stats(self)
        self.begin(fixture, self.row(sensor_file(fixture, 'temp1', 40000)))
        self.polled(fixture)
        fixture.call('display', False)
        self.assertEqual(fixture.state()['reads'], [False, False, True], 'the warnings are still on')
        fixture.call('warnings', False)
        self.assertEqual(fixture.state()['reads'], [False, False, False])
        fixture.call('log', True)
        self.assertEqual(fixture.state()['reads'], [False, True, True])
        fixture.call('log', False)
        self.assertEqual(fixture.state()['reads'], [False, False, False])

    def test_history_records_what_it_read(self):
        fixture = system_stats(self)
        core = sensor_file(fixture, 'core', 61000)
        fan = sensor_file(fixture, 'fan1', 900)
        cpu = sensor_file(fixture, 'cpu/temp1_input', 50000)
        self.begin(fixture, f'T|/sys/devices/cpu|coretemp|temp2|100000||{core}|Core 0', f'F|/sys/devices/fan|fan|fan1|{fan}|', shown=False)
        fixture.call('warnings', False)
        fixture.call('cover', 'own lock')
        fixture.call('cpu', cpu.parent)
        graphs = fixture.state()['graphs']
        fixture.call('log', True)
        fixture.wait(lambda: fixture.state()['cpuTemp'] == 50, 'the CPU temperature')
        self.polled(fixture)
        line = self.written(fixture)
        self.assertEqual((line['pkg'], line['hottest'], line['fan']), ('50', '61', '900'))
        self.assertGreaterEqual(float(line['load']), 0)

        sensor_file(fixture, 'core', 72000)
        fan.unlink()
        sensor_file(fixture, 'cpu/temp1_input', 58000)
        fixture.wait(lambda: fixture.state()['cpuTemp'] == 58 and fixture.state()['sensors'][0]['temp'] == 72, 'the new values')
        self.polled(fixture)
        line = self.written(fixture)
        self.assertEqual((line['pkg'], line['hottest'], line['fan']), ('58', '72', ''), 'the fan could not be read')
        self.assertEqual(fixture.state()['fan'], 900, 'the display keeps the last value')
        self.assertEqual(fixture.state()['graphs'], graphs, 'the graphs are for what is on screen')

        # Without the history nothing reads any more, so a value can only be an old one.
        fixture.call('log', False)
        fixture.wait(lambda: not self.workers(fixture, 'python'), 'the end of the logger')
        self.written(fixture)
        line = self.written(fixture)
        self.assertEqual((line['pkg'], line['hottest'], line['fan'], line['load']), ('', '', '', ''))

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
