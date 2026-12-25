#!/usr/bin/env python3
"""Dark mode schedules: the time rules in several time zones, then the real service."""
from datetime import datetime, timezone
import json
import os
import shutil
import subprocess
import time
import unittest
from unittest.mock import patch

from service_fixture import ROOT, probe, service_fixture, singleton


SERVICE = 'Services/Location/DarkModeService.qml'
HOUR = 60 * 60
SETTINGS = '''property QtObject data: QtObject {
  property QtObject colorSchemes: QtObject {
    property string schedulingMode: "off"
    property string manualSunrise: "06:00"
    property string manualSunset: "18:00"
    property bool darkMode: false
  }
}'''
# The deadline is delivered by the test instead of by waiting for it.
TIMER = '''import QtQuick
import qs.Commons
QtObject {
  property int interval: 0
  property bool running: false
  signal triggered
  function start() { running = true; }
  function restart() { running = true; }
  function stop() { running = false; }
  Component.onCompleted: Deadline.timer = this
}
'''
PROBE = probe('''
    function schedule(mode: string): void { Settings.data.colorSchemes.schedulingMode = mode; }
    function choose(dark: bool): void { Settings.data.colorSchemes.darkMode = dark; }
    function manual(sunrise: string, sunset: string): void {
      Settings.data.colorSchemes.manualSunrise = sunrise;
      Settings.data.colorSchemes.manualSunset = sunset;
    }
    // As in the real service, a forecast is there only for a known place.
    function forecast(text: string): void {
      const weather = JSON.parse(text);
      if (!weather)
        LocationService.coordinatesReady = false;
      LocationService.data.weather = weather;
      if (weather)
        LocationService.coordinatesReady = true;
    }
    function forecastEnds(): void { LocationService.data.weather = null; }
    function place(text: string): void {
      LocationService.coordinatesReady = false;
      const place = JSON.parse(text);
      if (!place)
        return;
      LocationService.stableLatitude = String(place.latitude);
      LocationService.stableLongitude = String(place.longitude);
      LocationService.coordinatesReady = true;
    }
    function expire(): void {
      if (Deadline.timer.running) {
        Deadline.timer.running = false;
        Deadline.timer.triggered();
      }
    }
    function resume(): void { Time.resumed(); }
    function state(): string {
      DarkModeService.update;
      return JSON.stringify({"dark": Settings.data.colorSchemes.darkMode, "waiting": Deadline.timer?.running ?? false});
    }
''', 'import qs.Commons\nimport qs.Services.Location')


def place_time(epoch, offset):
    return datetime.fromtimestamp(epoch + offset, timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')


def forecast(sunrise, sunset, offset=0):
    """Three days around the given sunrise and sunset, in the clock of the place."""
    days = [(sunrise + day * 24 * HOUR, sunset + day * 24 * HOUR) for day in (-1, 0, 1)]
    return json.dumps({'utc_offset_seconds': offset, 'daily': {
        'time': [place_time(rise, offset)[:10] for rise, _ in days],
        'sunrise': [place_time(rise, offset) for rise, _ in days],
        'sunset': [place_time(down, offset) for _, down in days]}})


def day(offset=0):
    now = int(time.time())
    return forecast(now - HOUR, now + 5 * HOUR, offset)


def night(offset=0):
    now = int(time.time())
    return forecast(now - 8 * HOUR, now - 2 * HOUR, offset)


def under_the_sun(side=1):
    """A place where it is about noon now, or midnight on the other side of the earth."""
    longitude = 180 - time.time() % (24 * HOUR) / (24 * HOUR) * 360
    if side < 0:
        longitude += 180 if longitude < 0 else -180
    return json.dumps({'latitude': 0, 'longitude': longitude})


class Rules(unittest.TestCase):
    def test_in_several_time_zones(self):
        runner = shutil.which('qmltestrunner') or '/usr/lib/qt6/bin/qmltestrunner'
        for zone in ('UTC', 'America/New_York', 'Asia/Kolkata'):
            result = subprocess.run([runner, '-input', str(ROOT / 'Scripts/dev/fixtures/tst_solar_schedule.qml')],
                                    env=dict(os.environ, TZ=zone, QT_QPA_PLATFORM='offscreen'),
                                    text=True, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, f'{zone}\n{result.stdout}{result.stderr}')


class DarkMode(unittest.TestCase):
    def started(self):
        context = service_fixture('dark-mode')
        self.fixture = fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        source = (ROOT / SERVICE).read_text()
        self.assertEqual(source.count('Timer {\n    id: timer\n'), 1)
        fixture.write(SERVICE, source.replace('Timer {\n    id: timer\n', 'DeadlineTimer {\n    id: timer\n'))
        fixture.write('Services/Location/DeadlineTimer.qml', TIMER)
        fixture.write('Commons/Deadline.qml', singleton('property var timer: null'))
        fixture.write('Services/Location/LocationService.qml',
                      singleton('''property bool coordinatesReady: false
property string stableLatitude: ""
property string stableLongitude: ""
property QtObject data: QtObject { property var weather: null }'''))
        fixture.write('Commons/Settings.qml', singleton(SETTINGS))
        fixture.write('Commons/Time.qml', singleton('signal resumed'))
        with patch.dict(os.environ, TZ='UTC'):
            fixture.start(PROBE)
        fixture.state()

    def assert_state(self, **expected):
        self.assertEqual({key: value for key, value in self.fixture.state().items() if key in expected}, expected)

    def test_off_ends_the_schedule(self):
        self.started()
        self.fixture.call('schedule', 'location')
        self.fixture.call('forecast', night())
        self.assert_state(dark=True, waiting=True)
        self.fixture.call('schedule', 'off')
        self.assert_state(waiting=False)
        self.fixture.call('choose', 'true')
        self.fixture.call('expire')
        self.fixture.call('forecast', day())
        self.assert_state(dark=True, waiting=False)

    def test_the_clock_of_the_place_decides(self):
        self.started()
        self.fixture.call('schedule', 'location')
        for hours in (12, -11, 5.5):
            offset = int(hours * HOUR)
            with self.subTest(hours=hours):
                self.fixture.call('forecast', 'null')
                self.fixture.call('choose', 'true')
                self.fixture.call('forecast', day(offset))
                self.assert_state(dark=False, waiting=True)
                self.fixture.call('forecast', 'null')
                self.assert_state(waiting=False)
                self.fixture.call('forecast', night(offset))
                self.assert_state(dark=True, waiting=True)

    def test_a_new_place_applies_at_once_and_a_refresh_leaves_the_users_choice(self):
        self.started()
        self.fixture.call('schedule', 'location')
        self.fixture.call('forecast', day())
        self.assert_state(dark=False)
        self.fixture.call('choose', 'true')
        self.fixture.call('forecast', day())
        self.assert_state(dark=True, waiting=True)
        self.fixture.call('choose', 'false')
        self.fixture.call('forecast', 'null')
        self.fixture.call('forecast', night())
        self.assert_state(dark=True, waiting=True)

    def test_a_known_place_needs_no_forecast(self):
        self.started()
        self.fixture.call('choose', 'true')
        self.fixture.call('schedule', 'location')
        self.assert_state(dark=True, waiting=False)
        self.fixture.call('place', under_the_sun())
        self.assert_state(dark=False, waiting=True)
        self.fixture.call('forecast', day())
        self.fixture.call('choose', 'true')
        self.fixture.call('forecastEnds')
        self.assert_state(dark=True, waiting=True)
        self.fixture.call('place', 'null')
        self.assert_state(dark=True, waiting=False)
        self.fixture.call('choose', 'false')
        self.fixture.call('place', under_the_sun(-1))
        self.assert_state(dark=True, waiting=True)
        self.fixture.call('schedule', 'off')
        self.assert_state(waiting=False)

    def test_sunset_turns_it_dark_and_an_early_deadline_does_not(self):
        self.started()
        self.fixture.call('schedule', 'location')
        sunset = int(time.time()) + 5
        self.fixture.call('forecast', forecast(sunset - 6 * HOUR, sunset))
        self.assert_state(dark=False, waiting=True)
        if time.time() < sunset - 1:
            self.fixture.call('expire')
            if time.time() < sunset:
                self.assert_state(dark=False, waiting=True)
        self.fixture.wait(lambda: time.time() > sunset, 'sunset')
        self.fixture.call('expire')
        self.assert_state(dark=True, waiting=True)

    def test_resuming_applies_the_schedule_as_it_is_then(self):
        self.started()
        self.fixture.call('schedule', 'location')
        self.fixture.call('forecast', night())
        self.fixture.call('choose', 'false')
        self.fixture.call('resume')
        self.assert_state(dark=True)
        self.fixture.call('schedule', 'off')
        self.fixture.call('choose', 'false')
        self.fixture.call('resume')
        self.assert_state(dark=False, waiting=False)

    def test_manual_times(self):
        self.started()
        now = datetime.now(timezone.utc)
        clock = [f'{(now.hour + hours) % 24:02}:{now.minute:02}' for hours in (-2, 8)]
        self.fixture.call('manual', *clock)
        self.fixture.call('choose', 'true')
        self.fixture.call('schedule', 'manual')
        self.assert_state(dark=False, waiting=True)
        self.fixture.call('manual', *reversed(clock))
        self.assert_state(dark=True, waiting=True)


if __name__ == '__main__':
    unittest.main()
