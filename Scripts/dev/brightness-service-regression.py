#!/usr/bin/env python3
"""Brightness requests, observed at a controlled backlight and DDC display."""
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
    function state(): string {
      const monitor = BrightnessService.monitors[0];
      return JSON.stringify({
        "brightness": monitor.brightness,
        "available": monitor.brightnessControlAvailable,
        "device": monitor.backlightDevice,
        "method": monitor.method,
        "error": monitor.commandError ?? "not reported",
        "screen": monitor.modelData.name
      });
    }
''', 'import qs.Commons\nimport qs.Services.Hardware')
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
      return JSON.stringify(failures);
    }
''', 'import "Helpers/BrightnessIntent.js" as Intent')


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
        fixture.program('ddcutil', '#!/bin/sh\nexit 1\n')
        return fixture

    def started(self):
        fixture = self.fixture()
        fixture.start(PROBE)
        fixture.call('map', fixture.work / 'backlight/panel')
        fixture.wait(lambda: abs(fixture.state()['brightness'] - 0.8) < 0.001, 'the first reading')
        return fixture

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


if __name__ == '__main__':
    unittest.main()
