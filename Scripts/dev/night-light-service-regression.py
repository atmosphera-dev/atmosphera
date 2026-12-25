#!/usr/bin/env python3
"""Night Light with real child processes. lease-consumer-units.py covers its rules."""
import os
import signal
import subprocess
import unittest

from service_fixture import probe, service_fixture, singleton


SETTINGS = '''property QtObject data: QtObject {
  property QtObject nightLight: QtObject {
    property bool enabled: false
    property bool forced: false
    property bool autoSchedule: true
    property int nightTemp: 3000
    property int dayTemp: 6500
    property string manualSunrise: "06:00"
    property string manualSunset: "18:00"
  }
}'''
LOCATION = '''property bool coordinatesReady: false
property string stableLatitude: ""
property string stableLongitude: ""'''
# Named wlsunset in the process table, like the real one.
WLSUNSET = '''#!/bin/sh
echo "$$ $*" >> "$WORK/started"
while :; do sleep 0.05; done
'''
PROBE = probe('''
    function enable(enabled: bool): void { Settings.data.nightLight.enabled = enabled; }
    function force(forced: bool): void { Settings.data.nightLight.forced = forced; }
    function locate(latitude: string, longitude: string): void {
      LocationService.stableLatitude = latitude;
      LocationService.stableLongitude = longitude;
      LocationService.coordinatesReady = true;
    }
    function loseLocation(): void { LocationService.coordinatesReady = false; }
    function state(): string { return JSON.stringify({"command": NightLightService.lastCommand}); }
''', 'import qs.Commons\nimport qs.Services.Location')


def alive(pid):
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    return True


class NightLight(unittest.TestCase):
    def started(self):
        context = service_fixture('night-light')
        fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        fixture.copy('Services/Location/NightLightService.qml')
        fixture.write('Services/Location/LocationService.qml', singleton(LOCATION))
        fixture.write('Services/UI/ToastService.qml', singleton('function showNotice(...args) {}'))
        fixture.write('Commons/Settings.qml', singleton(SETTINGS))
        fixture.write('Commons/Time.qml', singleton('signal resumed'))
        fixture.program('wlsunset', WLSUNSET)
        self.other = subprocess.Popen([str(fixture.bin / 'wlsunset'), 'unrelated'], env=fixture.environment())
        self.addCleanup(self.other.wait)
        self.addCleanup(self.other.kill)
        fixture.wait(lambda: fixture.lines('started'), 'the unrelated process')
        fixture.start(PROBE)
        # The service exists once something reads it.
        fixture.state()
        return fixture

    def own(self, fixture):
        return [line.split(' ', 1) for line in fixture.lines('started') if not line.endswith(' unrelated')]

    def test_only_the_own_process_is_stopped_and_it_follows_the_location(self):
        fixture = self.started()
        fixture.call('enable', True)
        fixture.call('locate', '47.6', '-122.3')
        first = fixture.wait(lambda: self.own(fixture), 'the first process')[0]
        self.assertIn('-l 47.6 -L -122.3', first[1])
        fixture.call('locate', '52.5', '13.4')
        second = fixture.wait(lambda: self.own(fixture)[1:], 'the process for the new position')
        self.assertEqual(len(second), 1)
        self.assertIn('-l 52.5 -L 13.4', second[0][1])
        self.assertFalse(alive(first[0]), 'the earlier process is gone')
        fixture.call('enable', False)
        fixture.wait(lambda: not alive(second[0][0]), 'the own process stops')
        self.assertIsNone(self.other.poll(), 'another wlsunset keeps running')

    def test_without_any_position_nothing_runs(self):
        fixture = self.started()
        fixture.call('force', True)
        fixture.call('enable', True)
        forced = fixture.wait(lambda: self.own(fixture), 'the forced process')[0]
        fixture.call('force', False)
        fixture.wait(lambda: not alive(forced[0]), 'the forced process stops')
        self.assertEqual(fixture.state()['command'], [])
        fixture.call('locate', '47.6', '-122.3')
        self.assertIn('-l 47.6', fixture.wait(lambda: self.own(fixture)[1:], 'the scheduled process')[0][1])

    def test_the_schedule_runs_on_while_a_new_place_is_looked_up(self):
        fixture = self.started()
        fixture.call('enable', True)
        fixture.call('locate', '47.6', '-122.3')
        first = fixture.wait(lambda: self.own(fixture), 'the first process')[0]
        fixture.call('loseLocation')
        self.assertIn('47.6', fixture.state()['command'])
        self.assertTrue(alive(first[0]))
        self.assertEqual(len(self.own(fixture)), 1, 'the same process')
        fixture.call('locate', '52.5', '13.4')
        self.assertIn('-l 52.5', fixture.wait(lambda: self.own(fixture)[1:], 'the process for the new place')[0][1])
        self.assertFalse(alive(first[0]))

    def test_the_process_ends_with_a_killed_shell(self):
        fixture = self.started()
        fixture.call('force', True)
        fixture.call('enable', True)
        orphan = fixture.wait(lambda: self.own(fixture), 'the first process')[0][0]
        self.assertTrue(alive(orphan))
        os.kill(fixture.child.pid, signal.SIGKILL)
        fixture.child.wait()
        fixture.child = None
        fixture.wait(lambda: not alive(orphan), 'the process ends with its shell')
        fixture.start(PROBE)
        fixture.state()
        fixture.call('force', True)
        fixture.call('enable', True)
        successor = fixture.wait(lambda: self.own(fixture)[1:], 'the process of the next shell')
        self.assertEqual(len(successor), 1)
        self.assertTrue(alive(successor[0][0]))
        self.assertIsNone(self.other.poll(), 'another wlsunset keeps running')


if __name__ == '__main__':
    unittest.main()
