#!/usr/bin/env python3
"""Brightness requests, observed at a controlled backlight and DDC display."""
import json
import os
import shutil
import unittest

from service_fixture import BACKLIGHT_SH, add_backlight, argument, probe, service_fixture, singleton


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
# Reading a backlight waits while $WORK/hold-read exists. $WORK/fail-read fails one reading.
CAT = '''#!/bin/sh
echo "$*" >> "$WORK/reads"
while [ -e "$WORK/hold-read" ]; do sleep 0.02; done
rm "$WORK/fail-read" 2> /dev/null && exit 1
exec /bin/cat "$@"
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
    function mapOutput(output: string, device: string): void {
      Settings.data.brightness.backlightDeviceMappings = [{"output": output, "device": device}];
    }
    function setAll(value: real): void { BrightnessService.setBrightness(value); }
    function outputs(): string {
      return JSON.stringify(BrightnessService.monitors.map(monitor => [monitor.modelData.name, monitor.brightnessControlAvailable, monitor.backlightDevice.split("/").pop(), Math.round(monitor.brightness * 100)]));
    }
    function changed(): string { return JSON.stringify(probe.changed); }
    function automatic(output: string): string { return BrightnessService.automaticBacklightDevice(output).split("/").pop(); }
    function scan(): void { BrightnessService.scanBacklightDevices(); }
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
  property var changed: []
  Connections {
    target: BrightnessService
    function onMonitorBrightnessChanged(monitor) { probe.changed.push(monitor.modelData.name); }
  }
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
      const older = Intent.request(state, 0.6, true).serial;
      Intent.discardThrough(state, older - 1);
      same("a request newer than the limit stays", Intent.latest(state, 0), 0.6);
      Intent.discardThrough(state, older);
      same("one at the limit goes", [Intent.takeReadyWrite(state), Intent.idle(state)], [null, true]);
      Intent.discardThrough(state, older);
      same("without a request nothing happens", Intent.idle(state), true);

      const apple = {"method": "apple"};
      const ddc = {"method": "ddcutil", "bus": "4"};
      const panel = {"method": "internal", "device": "/dev/a b;c"};
      same("apple reading", Backend.parseReading(apple, "101\\n"), {"value": 1, "maximum": 101});
      same("ddc reading", Backend.parseReading(ddc, "VCP 10 C 0 80\\n"), {"value": 0, "maximum": 80});
      same("panel reading", Backend.parseReading(panel, "50\\n200\\n"), {"value": 0.25, "maximum": 200});
      same("a reply in another format", Backend.parseReading(apple, "VCP 10 C 50 100"), null);
      same("empty replies", [apple, ddc, panel].map(b => Backend.parseReading(b, "")), [null, null, null]);
      same("no maximum", Backend.parseReading(panel, "5\\n0"), null);
      same("a path stays one argument", Backend.readCommand(panel), ["cat", "/dev/a b;c/brightness", "/dev/a b;c/max_brightness"]);
      same("panel write", Backend.writeCommand(panel, 0.5, 200, true), ["brightnessctl", "-d", "a b;c", "s", "50%", "-n"]);
      same("no empty argument", Backend.writeCommand(panel, 0.5, 200, false), ["brightnessctl", "-d", "a b;c", "s", "50%"]);
      same("no backlight, no command", [Backend.readCommand({"method": "internal", "device": ""}), Backend.writeCommand({"method": "internal", "device": ""}, 0.5, 100, false)], [null, null]);
      same("ddc write uses the display range", Backend.writeCommand(ddc, 0.5, 80, false).slice(-3), ["setvcp", "10", "40"]);
      same("no bus, no command", Backend.writeCommand({"method": "ddcutil", "bus": ""}, 0.5, 80, false), null);
      same("bus matters for ddc", Backend.key("ddcutil", "1", "") === Backend.key("ddcutil", "2", ""), false);
      same("bus is ignored elsewhere", Backend.key("internal", "1", "x"), Backend.key("internal", "2", "x"));
      same("another backlight is another backend", Backend.key("internal", "", "x") === Backend.key("internal", "", "y"), false);
      same("the backlight is ignored elsewhere", Backend.key("ddcutil", "1", "x"), Backend.key("ddcutil", "1", "y"));
      return JSON.stringify(failures);
    }
''', 'import "Helpers/BrightnessBackend.js" as Backend\nimport "Helpers/BrightnessIntent.js" as Intent')

OWNERS = probe('''
    function run(): string {
      const failures = [];
      const same = (name, actual, expected) => {
        if (JSON.stringify(actual) !== JSON.stringify(expected))
          failures.push(name + ": " + JSON.stringify(actual));
      };
      const pci = "/sys/devices/pci0000:00/0000:00:02.0";
      same("connector in a path", [pci + "/drm/card1/card1-eDP-1/intel_backlight", pci + "/drm/card0/card0-HDMI-A-1", pci + "/backlight/acpi_video0", ""].map(path => Backlights.connectorIn(path)), ["eDP-1", "HDMI-A-1", "", ""]);
      same("internal outputs", ["eDP-1", "LVDS-1", "DSI-1", "DP-1", "HDMI-A-1", "eDPX", ""].map(name => Backlights.isInternal(name)), [true, true, true, false, false, false, false]);
      same("device names", ["/sys/class/backlight/a b/", "x", ""].map(path => Backlights.deviceName(path)), ["a b", "x", ""]);
      const scan = [
        ["backlight", "/c/intel", pci + "/drm/card1/card1-eDP-1/intel", "11"],
        ["backlight", "/c/ddcci4", pci + "/i2c-4/4-0037/ddcci4/backlight/ddcci4", "12"],
        ["backlight", "/c/ddcci14", pci + "/i2c-14/14-0037/ddcci14/backlight/ddcci14", "13"],
        ["ddc", "/d/card1-HDMI-A-1/ddc", pci + "/i2c-4"],
        ["backlight", "cut short"]
      ].map(row => row.join("\\t")).join("\\n") + "\\n";
      same("scan", Backlights.parseScan(scan).map(b => [b.device, b.connector]), [["/c/intel", "eDP-1"], ["/c/ddcci4", "HDMI-A-1"], ["/c/ddcci14", ""]]);
      same("an empty scan", Backlights.parseScan(""), []);
      const identity = inode => Backlights.parseScan(["backlight", "/c/x", "/p/x", inode].join("\\t"))[0].identity;
      same("a replaced device has another identity", [identity("1") === identity("1"), identity("1") === identity("2")], [true, false]);

      const light = (name, connector) => ({"device": "/sys/class/backlight/" + name, "connector": connector});
      const owners = (outputs, lights, chosen, otherwise) => {
        const owned = Backlights.assign(outputs, lights, output => !(otherwise ?? []).includes(output), output => (chosen ?? {})[output] ?? "");
        return outputs.map(output => Backlights.deviceName(owned[output]?.device ?? ""));
      };
      const named = light("intel", "eDP-1"), plain = light("acpi", ""), other = light("nv", "");
      same("the connector decides", owners(["DP-1", "eDP-1"], [named]), ["", "intel"]);
      same("a named backlight before one without", owners(["DP-1", "eDP-1"], [plain, named]), ["", "intel"]);
      same("one internal panel, one backlight", owners(["DP-1", "eDP-1"], [plain]), ["", "acpi"]);
      same("no internal panel", owners(["DP-1"], [plain]), [""]);
      same("two internal panels", owners(["eDP-1", "eDP-2"], [plain]), ["", ""]);
      same("an ACPI backlight beside the GPU's, neither named", owners(["DP-1", "eDP-1"], [plain, light("intel", "")]), ["", "acpi"]);
      same("two GPUs, neither named", owners(["eDP-1", "HDMI-A-1"], [light("amdgpu_bl0", ""), other]), ["amdgpu_bl0", ""]);
      same("the first one that the user gave no other output", owners(["DP-1", "eDP-1"], [plain, other], {"DP-1": "acpi"}), ["acpi", "nv"]);
      same("a backlight of an absent output", owners(["DP-1"], [named]), [""]);
      same("the user's choice wins", owners(["DP-1", "eDP-1"], [named], {"DP-1": "intel"}), ["intel", ""]);
      same("and leaves the rest as it was", owners(["DP-1", "eDP-1"], [named, plain], {"DP-1": "acpi"}), ["acpi", "intel"]);
      const elsewhere = light("amdgpu_bl2", "eDP-2"), external = light("ddcci4", "HDMI-A-1");
      same("two GPUs, the backlight on the connector that no output uses", owners(["eDP-1", "DP-1"], [elsewhere]), ["amdgpu_bl2", ""]);
      same("one without a connector before that", owners(["eDP-1"], [elsewhere, plain]), ["acpi"]);
      same("its own before both", owners(["eDP-1"], [elsewhere, plain, named]), ["intel"]);
      same("the unused connector is external", owners(["eDP-1"], [external]), [""]);
      same("an external backlight is passed over", owners(["eDP-1"], [external, elsewhere]), ["amdgpu_bl2"]);
      same("the connector of a present output", owners(["eDP-1", "eDP-2"], [elsewhere]), ["", "amdgpu_bl2"]);
      same("an unused internal connector without an internal panel", owners(["DP-1"], [elsewhere]), [""]);
      same("a choice that is gone", owners(["DP-1", "eDP-1"], [named], {"eDP-1": "old", "DP-1": "old"}), ["", "intel"]);
      same("no backlight", owners(["eDP-1"], []), [""]);
      const both = (first, second, name) => ({[first]: name, [second]: name});
      same("an output controlled another way leaves its choice to the panel", owners(["DP-1", "eDP-1"], [named], {"DP-1": "intel"}, ["DP-1"]), ["", "intel"]);
      same("and doesn't use the one on its connector", owners(["HDMI-A-1", "eDP-1"], [external], {}, ["HDMI-A-1"]), ["", ""]);
      same("nor a fallback", owners(["eDP-1"], [plain], {}, ["eDP-1"]), [""]);
      same("a second internal panel still counts", owners(["eDP-1", "eDP-2"], [plain], {}, ["eDP-2"]), ["", ""]);
      same("of two with the same choice the panel wins", owners(["DP-1", "eDP-1"], [named, plain], both("DP-1", "eDP-1", "acpi")), ["", "acpi"]);
      same("the other one can have its own", owners(["HDMI-A-1", "eDP-1"], [external, plain], both("HDMI-A-1", "eDP-1", "acpi")), ["ddcci4", "acpi"]);
      same("of two external ones the first", owners(["DP-1", "DP-2"], [plain], both("DP-1", "DP-2", "acpi")), ["acpi", ""]);
      return JSON.stringify(failures);
    }
''', 'import "Helpers/BacklightOwners.js" as Backlights')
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
    def fixture(self, outputs=(), backlights=(('panel', 80), ('second', 30))):
        context = service_fixture('brightness')
        fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        fixture.copy('Services/Hardware/BrightnessService.qml')
        fixture.write('Commons/Settings.qml', singleton(SETTINGS))
        for backlight in backlights:
            add_backlight(fixture.work, *backlight)
        if outputs:
            screens = json.loads(fixture.screens.read_text())
            screens['screens'] = [dict(screens['screens'][0], name=name, x=800 * index) for index, name in enumerate(outputs)]
            fixture.screens.write_text(json.dumps(screens))
        fixture.program('sh', BACKLIGHT_SH)
        fixture.program('cat', CAT)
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

    def machine(self, outputs, *backlights):
        fixture = self.fixture(outputs, backlights)
        fixture.start(PROBE)
        return fixture

    def shows_outputs(self, fixture, *expected):
        """Each output: name, has a control, its backlight, its level. Their order is the platform's."""
        wanted = sorted(map(list, expected))
        try:
            fixture.wait(lambda: self.outputs(fixture) == wanted, f'outputs {wanted}')
        except AssertionError as error:
            raise AssertionError(f'outputs are {self.outputs(fixture)}\n{error}') from None

    def outputs(self, fixture):
        return sorted(json.loads(fixture.call('outputs')))

    def remove(self, fixture, name):
        link = fixture.work / 'backlight' / name
        shutil.rmtree(link.resolve())
        link.unlink()

    def detect(self, fixture, bus=None, connector='TEST-1'):
        text = 'No displays found\n' if bus is None else \
            f'Display 1\n   I2C bus:  /dev/i2c-{bus}\n   DRM connector: card1-{connector}\n   Model: Fixture\n'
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
            self.remove(fixture, device)
        fixture.call('refresh')
        fixture.wait(lambda: not fixture.state()['available'] or fixture.state()['device'].startswith('/sys/'), 'the control goes away')

    def test_owner_rules(self):
        fixture = self.fixture()
        fixture.start(OWNERS)
        self.assertEqual(fixture.call('run'), '[]')

    def test_second_output_does_not_get_the_panels_backlight(self):
        fixture = self.machine(('eDP-1', 'DP-1'), ('panel', 80, 'eDP-1'))
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 80), ('DP-1', False, '', 0))
        fixture.call('setAll', 0.4)
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 40), ('DP-1', False, '', 0))
        fixture.wait(lambda: self.level(fixture) == '40', 'the panel level')
        self.assertEqual(len(fixture.lines('writes')), 1)
        self.assertEqual(set(json.loads(fixture.call('changed'))), {'eDP-1'}, 'only the panel reports a change')

    def test_panel_keeps_its_backlight_without_a_connector_name(self):
        fixture = self.machine(('DP-1', 'eDP-1'), ('panel', 80))
        self.shows_outputs(fixture, ('DP-1', False, '', 0), ('eDP-1', True, 'panel', 80))

    def test_panel_uses_the_first_of_two_without_a_connector_name(self):
        fixture = self.machine(('eDP-1', 'DP-1'), ('acpi_video0', 80), ('nvidia_0', 30))
        self.shows_outputs(fixture, ('eDP-1', True, 'acpi_video0', 80), ('DP-1', False, '', 0))

    def test_external_backlights_follow_the_connector(self):
        fixture = self.fixture(('eDP-1', 'HDMI-A-1'), (('a-external', 30, '', 'pci/i2c-4/4-0037'), ('panel', 80, 'eDP-1')))
        connector = fixture.work / 'drm/card1-HDMI-A-1'
        connector.mkdir(parents=True)
        (connector / 'ddc').symlink_to(fixture.work / 'devices/pci/i2c-4')
        fixture.start(PROBE)
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 80), ('HDMI-A-1', True, 'a-external', 30))

    def test_mapping_moves_the_backlight(self):
        fixture = self.machine(('eDP-1', 'DP-1'), ('panel', 80, 'eDP-1'))
        fixture.call('mapOutput', 'DP-1', '/sys/class/backlight/panel')
        self.shows_outputs(fixture, ('eDP-1', False, '', 80), ('DP-1', True, 'panel', 80))
        fixture.call('mapOutput', 'DP-1', '/sys/class/backlight/gone')
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 80), ('DP-1', False, '', 80))

    def test_a_display_with_ddc_leaves_its_mapped_backlight_to_the_panel(self):
        fixture = self.machine(('eDP-1', 'DP-1'), ('panel', 80, 'eDP-1'))
        (fixture.work / 'bus-1').write_text('90')
        self.detect(fixture, 1, 'DP-1')
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 80), ('DP-1', False, '', 0))
        fixture.call('mapOutput', 'DP-1', '/sys/class/backlight/panel')
        self.shows_outputs(fixture, ('eDP-1', False, '', 80), ('DP-1', True, 'panel', 80))
        fixture.call('ddc', True)
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 80), ('DP-1', True, '', 90))
        fixture.call('ddc', False)
        self.shows_outputs(fixture, ('eDP-1', False, '', 80), ('DP-1', True, 'panel', 80))

    def test_the_panel_gets_a_backlight_that_two_outputs_are_mapped_to(self):
        fixture = self.machine(('DP-1', 'eDP-1'), ('panel', 80), ('second', 30))
        self.shows_outputs(fixture, ('DP-1', False, '', 0), ('eDP-1', True, 'panel', 80))
        fixture.call('map', '/sys/class/backlight/second')
        self.shows_outputs(fixture, ('DP-1', False, '', 0), ('eDP-1', True, 'second', 30))
        fixture.call('setAll', 0.5)
        fixture.wait(lambda: self.level(fixture, 'second') == '50', 'the level')
        self.assertEqual(len(fixture.lines('writes')), 1)

    def test_a_waiting_change_survives_one_failed_reading(self):
        fixture = self.machine(('eDP-1',), ('panel', 80, 'eDP-1'))
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 80))
        for name in ('hold-read', 'hold'):
            (fixture.work / name).touch()
        reads = len(fixture.lines('reads'))
        fixture.call('refresh')
        fixture.wait(lambda: len(fixture.lines('reads')) > reads, 'a reading under way')
        fixture.call('setThenDebounced', 0.2, 0.6)
        fixture.wait(lambda: len(fixture.lines('writes')) == 1, 'a write under way')
        fixture.wait(lambda: abs(fixture.state()['brightness'] - 0.6) < 0.001, 'a newer request that waits')
        reads = len(fixture.lines('reads'))
        (fixture.work / 'fail-read').touch()
        (fixture.work / 'hold-read').unlink()
        fixture.wait(lambda: len(fixture.lines('reads')) > reads, 'the same backlight is read again')
        (fixture.work / 'hold').unlink()
        fixture.wait(lambda: self.level(fixture) == '60', 'the waiting request on the device')
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 60))
        self.assertEqual([line.split()[3] for line in fixture.lines('writes')], ['20%', '60%'])

    def test_default_names_the_outputs_own_backlight(self):
        fixture = self.machine(('eDP-1', 'DP-1'), ('panel', 80, 'eDP-1'), ('second', 30))
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 80), ('DP-1', False, '', 0))
        fixture.call('mapOutput', 'eDP-1', '/sys/class/backlight/second')
        self.assertEqual([fixture.call('automatic', name) for name in ('eDP-1', 'DP-1')], ['panel', ''])

    def test_accepted_work_ends_when_the_backlight_is_replaced(self):
        fixture = self.machine(('eDP-1',), ('panel', 80, 'eDP-1'))
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 80))
        for name in ('hold-read', 'hold'):
            (fixture.work / name).touch()
        reads = len(fixture.lines('reads'))
        fixture.call('refresh')
        fixture.wait(lambda: len(fixture.lines('reads')) > reads, 'a reading under way')
        fixture.call('setThenDebounced', 0.2, 0.6)
        fixture.wait(lambda: len(fixture.lines('writes')) == 1, 'a write under way')
        fixture.wait(lambda: abs(fixture.state()['brightness'] - 0.6) < 0.001, 'a newer request that waits')
        self.remove(fixture, 'panel')
        add_backlight(fixture.work, 'replacement', 30, 'eDP-1')
        (fixture.work / 'hold-read').unlink()
        fixture.wait(lambda: fixture.state()['device'].endswith('/replacement'), 'the new backlight')
        (fixture.work / 'hold').unlink()
        self.shows_outputs(fixture, ('eDP-1', True, 'replacement', 30))
        fixture.call('set', 0.5)
        fixture.wait(lambda: self.level(fixture, 'replacement') == '50', 'a new request on the new backlight')
        self.assertEqual([line.split()[1:4:2] for line in fixture.lines('writes')], [['panel', '20%'], ['replacement', '50%']])

    def test_same_name_is_not_the_same_backlight(self):
        fixture = self.machine(('eDP-1',), ('panel', 80, 'eDP-1'))
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 80))
        (fixture.work / 'hold').touch()
        fixture.call('setThenDebounced', 0.2, 0.6)
        fixture.wait(lambda: len(fixture.lines('writes')) == 1, 'a write under way')
        fixture.wait(lambda: abs(fixture.state()['brightness'] - 0.6) < 0.001, 'a newer request that waits')
        add_backlight(fixture.work, 'panel', 30, place='card2/card2-eDP-1')
        reads = len(fixture.lines('reads'))
        fixture.call('scan')
        fixture.wait(lambda: len(fixture.lines('reads')) > reads, 'the replacement is noticed')
        (fixture.work / 'hold').unlink()
        # The command that was already running can't be called back.
        self.shows_outputs(fixture, ('eDP-1', True, 'panel', 20))
        fixture.call('set', 0.5)
        fixture.wait(lambda: self.level(fixture) == '50', 'a new request on the new backlight')
        self.assertEqual([line.split()[3] for line in fixture.lines('writes')], ['20%', '50%'])

    def test_request_before_the_first_scan_reaches_the_panel(self):
        fixture = self.fixture(('eDP-1',), (('panel', 80, 'eDP-1'),))
        (fixture.work / 'hold-scan').touch()
        fixture.start(PROBE)
        fixture.call('set', 0.3)
        self.assertEqual(fixture.lines('writes'), [])
        (fixture.work / 'hold-scan').unlink()
        fixture.wait(lambda: self.level(fixture) == '30', 'the early request on the panel')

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
