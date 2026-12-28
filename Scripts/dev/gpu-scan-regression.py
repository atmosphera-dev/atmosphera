#!/usr/bin/env python3
"""What a new GPU scan finds, and late answers to the one it replaced, over held sensor files and programs."""
import fcntl
import json
import os
from pathlib import Path
import signal
import unittest

from service_fixture import probe
from system_stat_fixture import system_stats


PROBE = probe('''
    function dgpu(enabled: bool): void { Settings.data.systemMonitor.enableDgpuMonitoring = enabled; }
    function display(): void { SystemStatService.registerComponent("fixture"); }
    function steps(): void {
      const step = name => SystemStatService.continueGpuScan(SystemStatService._gpuScan, () => probe.steps = probe.steps.concat([name]));
      step("retired");
      SystemStatService.retireGpuScan();
      step("current");
    }
    function needs(): bool { return SystemStatService.needsThermalZones(); }
    function cpuZones(): void { SystemStatService._cpuUsesThermalZones = true; }
    function retire(): void { SystemStatService.retireGpuScan(); }
    function state(): string {
      return JSON.stringify({
        "available": SystemStatService.gpuAvailable,
        "type": SystemStatService.gpuType,
        "temperature": SystemStatService.gpuTemp,
        "history": SystemStatService.gpuTempHistory,
        "found": SystemStatService.foundGpuSensors.map(gpu => [gpu.type, gpu.hasDedicatedVram]),
        "cpu": SystemStatService.cpuTempSensorName,
        "steps": probe.steps
      });
    }
''', 'import qs.Commons\nimport qs.Services.System', '  property var steps: []')

# While $WORK/hold-NAME exists, the program notes that it was asked and waits.
HOLD = '''#!/bin/bash
hold() {
  [ -e "$WORK/hold-$1" ] && echo "$1" >> "$WORK/asked"
  while [ -e "$WORK/hold-$1" ]; do /bin/sleep 0.02; done
}
'''
# It answers for the nvidia-smi of the test, if there is one, never for the machine's.
SH = HOLD + '''if [ "$2" = "command -v nvidia-smi" ]; then
  hold check
  [ -x "$WORK/bin/nvidia-smi" ] && echo "$WORK/bin/nvidia-smi"
  exit
fi
exec /bin/sh "$@"
'''
NVIDIA_SMI = HOLD + 'hold temperature\necho 77\n'


class HeldFile:
    """A file whose readers wait in open() until release(): this process has a lease on it."""
    def __init__(self, path):
        self.descriptor = os.open(path, os.O_RDWR)
        # The kernel tells about a waiting reader with this signal.
        signal.signal(signal.SIGIO, lambda *_: None)
        fcntl.fcntl(self.descriptor, fcntl.F_SETLEASE, fcntl.F_WRLCK)

    def asked(self):
        return fcntl.fcntl(self.descriptor, fcntl.F_GETLEASE) != fcntl.F_WRLCK

    def release(self):
        if self.descriptor is not None:
            fcntl.fcntl(self.descriptor, fcntl.F_SETLEASE, fcntl.F_UNLCK)
            os.close(self.descriptor)
            self.descriptor = None


class GpuScan(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture = system_stats(self)
        self.sys = fixture.work / 'sys'
        service = fixture.shell / 'Services/System/SystemStatService.qml'
        text = service.read_text()
        for name in ('hwmon/hwmon', 'thermal/thermal_zone'):
            self.assertIn(f'`/sys/class/{name}${{', text)
            text = text.replace(f'`/sys/class/{name}${{', f'`{self.sys}/{name}${{')
        service.write_text(text)
        fixture.program('sh', SH)
        # A CPU sensor of its own, so that only the GPU can need the thermal zones.
        self.sensor('hwmon/hwmon1/name', 'k10temp')

    def sensor(self, name, value):
        path = self.sys / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'{value}\n')
        return path

    def held(self, path):
        held = HeldFile(path)
        self.addCleanup(held.release)
        return held

    def hold(self, name):
        path = self.fixture.work / f'hold-{name}'
        path.touch()
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    def asked(self, name, times=1):
        self.fixture.wait(lambda: self.fixture.lines('asked').count(name) == times, f'{name} was asked for')

    def start(self):
        self.fixture.start(PROBE)
        self.fixture.state()

    def selected(self, kind):
        return self.fixture.wait(lambda: (state := self.fixture.state())['available'] and state['type'] == kind and state, f'{kind} selected')

    def programs(self, name):
        """The shell's own children that run this program."""
        found = []
        for pid in Path(f'/proc/{self.fixture.child.pid}/task/{self.fixture.child.pid}/children').read_text().split():
            try:
                command = Path(f'/proc/{pid}/cmdline').read_bytes()
            except (FileNotFoundError, ProcessLookupError):
                continue  # It exited while we looked.
            if name.encode() in command:
                found.append(pid)
        return found

    def delivered(self, name=''):
        """Whatever was released has reached the service: the program is gone, and the shell went on."""
        if name:
            self.fixture.wait(lambda: not self.programs(name), f'{name} has ended')
        for _ in range(3):
            state = self.fixture.state()
        return state

    def test_steps_of_a_retired_scan(self):
        self.start()
        self.fixture.call('steps')
        self.fixture.wait(lambda: 'current' in self.fixture.state()['steps'], 'the step of the current scan')
        self.assertEqual(self.fixture.state()['steps'], ['current'])

    def test_late_memory_size(self):
        self.sensor('hwmon/hwmon0/name', 'amdgpu')
        self.sensor('hwmon/hwmon0/temp1_input', 40000)
        memory = self.held(self.sensor('hwmon/hwmon0/device/mem_info_vram_total', 8 << 30))
        self.fixture.program('nvidia-smi', NVIDIA_SMI)
        check = self.hold('check')
        self.start()
        self.fixture.wait(memory.asked, 'the first scan asks for the memory size')
        self.fixture.call('dgpu', True)
        self.asked('check')
        memory.release()
        state = self.delivered()
        self.assertEqual((state['available'], state['found']), (False, [['amd', False]]))
        check.unlink()
        self.assertEqual(self.selected('amd')['found'], [['amd', True], ['nvidia', True]])
        self.assertNotIn('TypeError', self.fixture.log.read_text())

    def test_late_nvidia_check(self):
        name = self.sensor('hwmon/hwmon0/name', 'amdgpu')
        self.sensor('hwmon/hwmon0/temp1_input', 40000)
        self.fixture.program('nvidia-smi', NVIDIA_SMI)
        self.start()
        self.selected('amd')
        check = self.hold('check')
        self.fixture.call('dgpu', True)
        self.asked('check')
        scan = self.held(name)
        self.fixture.call('dgpu', False)
        self.fixture.call('dgpu', True)
        self.fixture.wait(scan.asked, 'the last scan looks for sensors')
        check.unlink()
        state = self.delivered('command -v nvidia-smi')
        self.assertEqual((state['available'], state['found']), (False, []))
        scan.release()
        self.assertEqual(self.selected('nvidia')['found'], [['amd', False], ['nvidia', True]])

    def test_late_temperature(self):
        self.sensor('hwmon/hwmon0/name', 'amdgpu')
        self.sensor('hwmon/hwmon0/temp1_input', 40000)
        self.fixture.program('nvidia-smi', NVIDIA_SMI)
        read = self.hold('temperature')
        self.start()
        self.fixture.call('display')
        self.selected('amd')
        self.fixture.call('dgpu', True)
        self.selected('nvidia')
        self.asked('temperature')
        self.fixture.call('dgpu', False)
        self.selected('amd')
        self.fixture.wait(lambda: self.fixture.state()['temperature'] == 40, 'the temperature of the other GPU')
        read.unlink()
        state = self.delivered('nvidia-smi')
        self.assertEqual(state['temperature'], 40)
        self.assertNotIn(77, state['history'])
        # The way back still works, and takes the new answer.
        self.fixture.call('dgpu', True)
        self.fixture.wait(lambda: self.fixture.state()['temperature'] == 77, 'the temperature from nvidia-smi')

    def test_late_thermal_zone(self):
        zone = self.held(self.sensor('thermal/thermal_zone0/type', 'gpu-avg-thermal'))
        self.sensor('thermal/thermal_zone0/temp', 50000)
        self.sensor('thermal/thermal_zone1/type', 'cpu-0-thermal')
        self.start()
        self.fixture.call('dgpu', True)
        self.fixture.wait(zone.asked, 'the scan reads the thermal zones')
        self.fixture.call('dgpu', False)
        zone.release()
        self.fixture.wait(lambda: self.fixture.state()['cpu'] == 'thermal_zone', 'the zones of the CPU, which are still wanted')
        self.assertEqual(self.delivered()['available'], False)
        self.fixture.call('dgpu', True)
        self.selected('thermal_zone')

    def zones(self, **zones):
        """Thermal zones 0, 1, ...: their type, with - for _, and temperature."""
        for number, (name, celsius) in enumerate(zones.items()):
            self.sensor(f'thermal/thermal_zone{number}/type', name.replace('_', '-'))
            self.sensor(f'thermal/thermal_zone{number}/temp', celsius * 1000)

    def rescan(self, enabled):
        """Switch dGPU monitoring. The old selection is gone when this returns."""
        self.fixture.call('dgpu', enabled)

    def zone_temperature(self, celsius):
        self.selected('thermal_zone')
        self.fixture.wait(lambda: self.fixture.state()['temperature'] == celsius, f'{celsius} degrees from the thermal zones')

    def test_thermal_zones_after_a_rescan(self):
        self.zones(gpu0_thermal=60, gpu1_thermal=45)
        self.start()
        self.fixture.call('display')
        self.rescan(True)
        self.zone_temperature(60)
        self.rescan(False)
        # The CPU has a sensor of its own, so nothing reads the zones now.
        ended = 'skipping nvidia-smi'
        self.fixture.wait(lambda: self.fixture.log.read_text().count(ended) == 2, 'the end of the scan without dGPU monitoring')
        self.assertEqual(self.delivered()['available'], False)
        # The next scan takes what is there now, not the zones from before.
        self.zones(gpu0_thermal=60, gpu1_thermal=45, gpu_avg_thermal=50)
        self.rescan(True)
        self.zone_temperature(50)

    def test_thermal_zones_shared_with_the_cpu(self):
        (self.sys / 'hwmon/hwmon1/name').unlink()
        self.zones(cpu_0_thermal=40, gpu0_thermal=60)
        self.start()
        self.fixture.call('display')
        self.zone_temperature(60)
        for enabled in (True, False, True):
            self.rescan(enabled)
            self.zone_temperature(60)
        self.assertEqual(self.fixture.state()['cpu'], 'thermal_zone')

    def test_thermal_zones_beside_a_discrete_gpu(self):
        (self.sys / 'hwmon/hwmon1/name').unlink()
        self.sensor('hwmon/hwmon0/name', 'amdgpu')
        self.sensor('hwmon/hwmon0/temp1_input', 40000)
        self.sensor('hwmon/hwmon0/device/mem_info_vram_total', 8 << 30)
        self.zones(cpu_0_thermal=40, gpu0_thermal=60)
        self.start()
        self.selected('thermal_zone')
        self.rescan(True)
        self.selected('amd')
        self.rescan(False)
        self.selected('thermal_zone')

    def test_who_needs_thermal_zones(self):
        self.zones(gpu0_thermal=60)
        self.start()
        self.fixture.wait(lambda: 'skipping nvidia-smi' in self.fixture.log.read_text(), 'the end of the first scan')
        self.assertEqual(self.fixture.call('needs'), 'false', 'dGPU monitoring is off')
        self.rescan(True)
        self.selected('thermal_zone')
        self.assertEqual(self.fixture.call('needs'), 'false', 'this scan has read them')
        self.fixture.call('retire')
        self.assertEqual(self.fixture.call('needs'), 'true', 'a new scan has not')
        self.rescan(False)
        self.assertEqual(self.fixture.call('needs'), 'false', 'off again')
        self.fixture.call('cpuZones')
        self.assertEqual(self.fixture.call('needs'), 'true', 'the CPU needs them too')


if __name__ == '__main__':
    unittest.main()
