#!/usr/bin/env python3
"""Brightness requests, observed at a controlled backlight and DDC display."""
import os
import shutil
import unittest

from service_fixture import argument, probe, service_fixture, singleton


SETTINGS = '''property QtObject data: QtObject {
  property QtObject brightness: QtObject {
    property bool enableDdcSupport: false
    property bool enforceMinimum: false
    property int brightnessStep: 5
    property var backlightDeviceMappings: []
  }
}'''
# Each call logs its arguments, waits for the gate, then acts on the "hardware".
BRIGHTNESSCTL = '''#!/bin/sh
echo "$*" >> "$WORK/writes"
while [ -e "$WORK/hold" ]; do sleep 0.02; done
[ -e "$WORK/fail" ] && exit 1
percent=${4%\\%}
echo "$percent" > "$WORK/backlight/$2/brightness"
'''
# A display answers for its own bus, once nothing holds that bus.
DDCUTIL = '''#!/bin/sh
if [ "$1" = detect ]; then cat "$WORK/detect"; exit 0; fi
bus=$2
echo "$*" >> "$WORK/ddc"
while [ -e "$WORK/hold-$bus" ]; do sleep 0.02; done
case "$*" in *getvcp*) echo "VCP 10 C $(cat "$WORK/bus-$bus") 100";; esac
'''
PROBE = probe('''
    function map(device: string): void {
      Settings.data.brightness.backlightDeviceMappings = Quickshell.screens.map(s => ({"output": s.name, "device": device}));
    }
    function ddc(enabled: bool): void { Settings.data.brightness.enableDdcSupport = enabled; }
    function set(value: real): void { BrightnessService.monitors[0].setBrightness(value); }
    function debounced(values: string): void {
      JSON.parse(values).forEach(value => BrightnessService.monitors[0].setBrightnessDebounced(value));
    }
    function setThenDebounced(first: real, last: real): void {
      BrightnessService.monitors[0].setBrightness(first);
      BrightnessService.monitors[0].setBrightnessDebounced(last);
    }
    function increase(times: int): void {
      for (let i = 0; i < times; i++)
        BrightnessService.increaseBrightness();
    }
    function mapThenSet(device: string, value: real): void {
      map(device);
      set(value);
    }
    function refresh(): void { BrightnessService.monitors[0].refreshBrightnessFromSystem(); }
    function shortenLimits(): void {
      const monitor = BrightnessService.monitors[0];
      if (monitor.writer) {
        monitor.writer.limit = 100;
        monitor.writer.grace = 100;
      }
    }
    function state(): string {
      const monitor = BrightnessService.monitors[0];
      return JSON.stringify({
        "brightness": monitor.brightness,
        "available": monitor.brightnessControlAvailable,
        "device": monitor.backlightDevice,
        "method": monitor.method,
        "error": monitor.commandError ?? "not reported",
        "screen": monitor.modelData.name,
        "shown": probe.shown
      });
    }
''', 'import qs.Commons\nimport qs.Services.Hardware', '''
  property var shown: []
  Connections {
    target: BrightnessService.monitors[0] ?? null
    function onBrightnessChanged() { probe.shown.push(BrightnessService.monitors[0].brightness); }
  }
''')
UNITS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const state = Intent.create();
      Intent.request(state, 0.2, true);
      const first = Intent.takeReadyWrite(state);
      same("sends the request", first.value, 0.2);
      Intent.request(state, 0.3, false);
      Intent.request(state, 0.4, false);
      same("steps build on the newest request", Intent.latest(state, 0.2), 0.4);
      same("one write at a time", Intent.takeReadyWrite(state), null);
      same("settles its own write", Intent.settleWrite(state, first), true);
      same("settles once", Intent.settleWrite(state, first), false);
      same("waits for the debounce", Intent.takeReadyWrite(state), null);
      Intent.markReady(state);
      const second = Intent.takeReadyWrite(state);
      same("sends the newest value", second.value, 0.4);
      same("ignores an older write", Intent.settleWrite(state, first), false);
      same("keeps the current write", state.writing === second, true);
      same("shows the current value with no request", Intent.latest(state, 0.7), 0.7);
      same("clamps low", Intent.clamp(-1, 0.01), 0.01);
      same("clamps high", Intent.clamp(2, 0), 1);
      Intent.request(state, 0.5, true);
      Intent.settleWrite(state, second);
      Intent.discard(state);
      same("a discarded request is not sent", Intent.takeReadyWrite(state), null);
      same("nothing left to do", Intent.idle(state), true);

      const apple = {"method": "apple"};
      const ddc = {"method": "ddcutil", "bus": "4"};
      const panel = {"method": "internal", "mapped": "", "device": "/dev/a b;c"};
      same("apple reading", Backend.parseReading(apple, "101\\n"), {"value": 1, "maximum": 101});
      same("ddc reading", Backend.parseReading(ddc, "VCP 10 C 0 80\\n"), {"value": 0, "maximum": 80});
      same("panel reading", Backend.parseReading(panel, "50\\n200\\n"), {"value": 0.25, "maximum": 200});
      same("panel probe", Backend.parseProbe(panel, "/dev/a b;c\\n50\\n200\\n"), {"value": 0.25, "maximum": 200, "device": "/dev/a b;c"});
      same("a reply in another format", Backend.parseReading(apple, "VCP 10 C 50 100"), null);
      same("empty replies", [apple, ddc, panel].map(b => Backend.parseProbe(b, "")), [null, null, null]);
      same("no maximum", Backend.parseReading(panel, "5\\n0"), null);
      same("a path stays one argument", Backend.readCommand(panel), ["cat", "/dev/a b;c/brightness", "/dev/a b;c/max_brightness"]);
      same("panel write", Backend.writeCommand(panel, 0.5, 200, true), ["brightnessctl", "-d", "a b;c", "s", "50%", "-n"]);
      same("no empty argument", Backend.writeCommand(panel, 0.5, 200, false), ["brightnessctl", "-d", "a b;c", "s", "50%"]);
      same("ddc write uses the display range", Backend.writeCommand(ddc, 0.5, 80, false).slice(-3), ["setvcp", "10", "40"]);
      same("no bus, no command", Backend.writeCommand({"method": "ddcutil", "bus": ""}, 0.5, 80, false), null);
      same("bus matters for ddc", Backend.key("ddcutil", "1", "") === Backend.key("ddcutil", "2", ""), false);
      same("bus is ignored elsewhere", Backend.key("internal", "1", "x"), Backend.key("internal", "2", "x"));
      return JSON.stringify(failures);
    }
''', 'import "Helpers/BrightnessBackend.js" as Backend\nimport "Helpers/BrightnessIntent.js" as Intent')

CONTROL = probe('''
    function map(device: string): void {
      Settings.data.brightness.backlightDeviceMappings = [{"output": "TEST-1", "device": device}];
    }
    function press(pressed: bool): void { control.press(pressed); }
    function edit(value: real): void { control.edit(value); }
    function stepTwice(change: real): void {
      control.step(change);
      control.step(change);
    }
    function editThenMap(value: real, device: string): void {
      control.edit(value);
      map(device);
    }
    function refresh(): void { control.monitor.refreshBrightnessFromSystem(); }
    function state(): string {
      return JSON.stringify({"shown": control.value, "brightness": control.monitor.brightness, "available": control.available});
    }
''', 'import "Helpers"\nimport qs.Commons\nimport qs.Services.Hardware', '''
  BrightnessControl {
    id: control
    monitor: BrightnessService.monitors[0] ?? null
  }
''')


class BrightnessService(unittest.TestCase):
    def fixture(self):
        context = service_fixture('brightness')
        fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        fixture.copy('Services/Hardware/BrightnessService.qml')
        fixture.write('Commons/Settings.qml', singleton(SETTINGS))
        for name, level in (('panel', 80), ('second', 30)):
            device = fixture.work / 'backlight' / name
            device.mkdir(parents=True)
            (device / 'brightness').write_text(f'{level}\n')
            (device / 'max_brightness').write_text('100\n')
        fixture.program('brightnessctl', BRIGHTNESSCTL)
        fixture.program('asdbctl', '#!/bin/sh\nexit 1\n')
        fixture.program('ddcutil', DDCUTIL)
        self.detect(fixture)
        return fixture

    def started(self):
        fixture = self.fixture()
        fixture.start(PROBE)
        fixture.call('map', fixture.work / 'backlight/panel')
        fixture.wait(lambda: abs(fixture.state()['brightness'] - 0.8) < 0.001, 'the first reading')
        return fixture

    def detect(self, fixture, bus=None):
        text = 'No displays found\n' if bus is None else \
            f'Display 1\n   I2C bus:  /dev/i2c-{bus}\n   DRM connector: card1-TEST-1\n   Model: Fixture\n'
        (fixture.work / 'detect').write_text(text)

    def level(self, fixture, device='panel'):
        return fixture.work.joinpath('backlight', device, 'brightness').read_text().strip()

    def test_intent(self):
        fixture = self.fixture()
        fixture.start(UNITS)
        self.assertEqual(fixture.call('run'), '[]')

    def test_newest_request_during_a_write_reaches_the_device(self):
        fixture = self.started()
        hold = fixture.work / 'hold'
        hold.touch()
        fixture.call('set', 0.2)
        fixture.wait(lambda: len(fixture.lines('writes')) == 1, 'the first write')
        fixture.call('debounced', '[0.3, 0.4, 0.6]')
        fixture.wait(lambda: abs(fixture.state()['brightness'] - 0.6) < 0.001, 'the newest value on screen')
        hold.unlink()
        fixture.wait(lambda: self.level(fixture) == '60', 'the newest value on the device')
        self.assertEqual([line.split()[3] for line in fixture.lines('writes')], ['20%', '60%'])

    def test_request_right_after_another_is_not_lost(self):
        fixture = self.started()
        fixture.call('setThenDebounced', 0.2, 0.7)
        fixture.wait(lambda: self.level(fixture) == '70', 'the later value on the device')

    def test_steps_accumulate(self):
        fixture = self.started()
        fixture.call('increase', 3)
        fixture.wait(lambda: self.level(fixture) == '95', 'three steps on the device')

    def test_arguments_for_the_shell(self):
        self.assertEqual([argument(value) for value in (True, False, 1, -0.5, 'True', '', '[1, 2]', '{"a": [1]}')],
                         ['true', 'false', '1', '-0.5', 'True', '', ' [1, 2]', '{"a": [1]}'])

    def test_missing_program_does_not_block_later_requests(self):
        fixture = self.started()
        (fixture.bin / 'brightnessctl').unlink()
        fixture.call('set', 0.2)
        fixture.wait(lambda: fixture.state()['error'], 'the failed start')
        self.assertEqual(self.level(fixture), '80')
        fixture.program('brightnessctl', BRIGHTNESSCTL)
        fixture.call('set', 0.5)
        fixture.wait(lambda: self.level(fixture) == '50', 'the next request on the device')
        fixture.wait(lambda: not fixture.state()['error'], 'the error clears')

    def test_failed_write_sends_the_newer_request(self):
        fixture = self.started()
        for name in ('hold', 'fail'):
            (fixture.work / name).touch()
        fixture.call('set', 0.2)
        fixture.wait(lambda: len(fixture.lines('writes')) == 1, 'the first write')
        fixture.call('set', 0.4)
        (fixture.work / 'hold').unlink()
        fixture.wait(lambda: len(fixture.lines('writes')) == 2, 'the newer write')
        fixture.wait(lambda: fixture.state()['error'], 'the failure is kept')
        self.assertEqual(len(fixture.lines('writes')), 2, 'a failed value is not repeated')

    def test_command_that_never_exits_is_stopped(self):
        fixture = self.started()
        fixture.call('shortenLimits')
        fixture.program('brightnessctl', '''#!/bin/sh
trap '' TERM
echo $$ > "$WORK/hung"
while :; do sleep 0.02; done
''')
        fixture.call('set', 0.2)
        fixture.wait(lambda: fixture.lines('hung'), 'the hung command')
        fixture.program('brightnessctl', BRIGHTNESSCTL)
        fixture.call('set', 0.5)
        fixture.wait(lambda: self.level(fixture) == '50', 'the next request on the device')
        with self.assertRaises(ProcessLookupError):
            os.kill(int(fixture.lines('hung')[0]), 0)

    def test_late_reply_from_another_bus_is_dropped(self):
        fixture = self.started()
        (fixture.work / 'bus-1').write_text('90')
        (fixture.work / 'bus-2').write_text('30')
        hold = fixture.work / 'hold-1'
        hold.touch()
        self.detect(fixture, 1)
        fixture.call('ddc', True)
        fixture.wait(lambda: any(' getvcp ' in line and line.startswith('-b 1 ') for line in fixture.lines('ddc')), 'the first bus is asked')
        fixture.call('ddc', False)
        fixture.wait(lambda: fixture.state()['method'] == 'internal', 'the panel takes over')
        self.detect(fixture, 2)
        fixture.call('ddc', True)
        fixture.wait(lambda: fixture.state()['method'] == 'ddcutil', 'the second bus takes over')
        hold.unlink()
        fixture.wait(lambda: abs(fixture.state()['brightness'] - 0.3) < 0.001, 'the reading from the second bus')
        self.assertNotIn(0.9, fixture.state()['shown'], 'the reading from the first bus')

    def test_request_after_a_device_change_goes_to_the_new_device(self):
        fixture = self.started()
        fixture.call('mapThenSet', fixture.work / 'backlight/second', 0.55)
        fixture.wait(lambda: self.level(fixture, 'second') == '55', 'the request on the new device')
        self.assertEqual(self.level(fixture), '80')

    def test_removed_backlight_is_no_longer_available(self):
        fixture = self.started()
        for device in ('panel', 'second'):
            shutil.rmtree(fixture.work / 'backlight' / device)
        fixture.call('refresh')
        fixture.wait(lambda: not fixture.state()['available'] or fixture.state()['device'].startswith('/sys/'), 'the control goes away')

    def control(self, level):
        fixture = self.fixture()
        (fixture.work / 'backlight/panel/brightness').write_text(f'{level}\n')
        fixture.start(CONTROL)
        fixture.call('map', fixture.work / 'backlight/panel')
        fixture.wait(lambda: fixture.state()['available'], 'the control')
        return fixture

    def shows(self, fixture, level):
        fixture.wait(lambda: abs(fixture.state()['shown'] - level) < 0.001, f'the control shows {level}')

    def test_control_shows_the_first_reading_and_zero(self):
        fixture = self.control(65)
        self.shows(fixture, 0.65)
        fixture.call('map', fixture.work / 'backlight/second')
        self.shows(fixture, 0.3)
        (fixture.work / 'backlight/second/brightness').write_text('0\n')
        fixture.call('refresh')
        self.shows(fixture, 0)
        self.assertEqual(fixture.lines('writes'), [], 'showing a reading writes nothing')

    def test_control_starts_at_zero(self):
        fixture = self.control(0)
        self.shows(fixture, 0)
        self.assertEqual(fixture.lines('writes'), [])

    def test_control_press_writes_nothing_and_an_edit_reaches_the_device(self):
        fixture = self.control(40)
        self.shows(fixture, 0.4)
        fixture.call('press', True)
        (fixture.work / 'backlight/panel/brightness').write_text('70\n')
        fixture.call('refresh')
        fixture.wait(lambda: abs(fixture.state()['brightness'] - 0.7) < 0.001, 'the reading made while pressed')
        self.assertAlmostEqual(fixture.state()['shown'], 0.4)
        fixture.call('press', False)
        self.shows(fixture, 0.7)
        self.assertEqual(fixture.lines('writes'), [])
        fixture.call('edit', 0.25)
        self.shows(fixture, 0.25)
        fixture.wait(lambda: self.level(fixture) == '25', 'the edit on the device')

    def test_control_steps_add_up_and_stay_in_range(self):
        fixture = self.control(40)
        self.shows(fixture, 0.4)
        fixture.call('stepTwice', 0.05)
        fixture.wait(lambda: self.level(fixture) == '50', 'both steps on the device')
        self.assertEqual(len(fixture.lines('writes')), 1)
        fixture.call('stepTwice', -0.4)
        fixture.wait(lambda: self.level(fixture) == '0', 'the lowest value on the device')
        fixture.call('stepTwice', 0.8)
        fixture.wait(lambda: self.level(fixture) == '100', 'the highest value on the device')

    def test_control_edit_does_not_follow_a_device_change(self):
        fixture = self.control(40)
        self.shows(fixture, 0.4)
        fixture.call('editThenMap', 0.9, fixture.work / 'backlight/second')
        self.shows(fixture, 0.3)
        fixture.call('edit', 0.5)
        fixture.wait(lambda: self.level(fixture, 'second') == '50', 'a new edit on the new device')
        self.assertEqual(len(fixture.lines('writes')), 1)
        self.assertEqual(self.level(fixture), '40')


if __name__ == '__main__':
    unittest.main()
