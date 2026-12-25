#!/usr/bin/env python3
"""The real LocationService against a local server that answers when a test says so."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import unittest
from urllib.parse import parse_qs, urlsplit

from service_fixture import ROOT, probe, service_fixture, singleton


SERVICE = 'Services/Location/LocationService.qml'
HOSTS = {'https://nominatim.openstreetmap.org': 'geocode', 'https://api.open-meteo.com': 'forecast',
         'https://ip-api.com': 'address'}
SETTINGS = '''property string cacheDir: "%s/"
property bool isLoaded: %s
property bool readOnly: %s
property bool cacheReadable: %s
property QtObject data: QtObject {
  property QtObject location: QtObject {
    property string name: "%s"
    property bool autoLocate: false
    property bool weatherEnabled: %s
    property bool weatherTaliaMascotAlways: false
  }
  property QtObject colorSchemes: QtObject { property string schedulingMode: "off" }
}'''
PROBE = probe('''
    function name(name: string): void { Settings.data.location.name = name; }
    function settingsLoaded(): void { Settings.isLoaded = true; }
    function autoLocate(on: bool): void { Settings.data.location.autoLocate = on; }
    function cacheReadable(): void { Settings.cacheReadable = true; }
    function weather(shown: bool): void { Settings.data.location.weatherEnabled = shown; }
    function schedule(mode: string): void { Settings.data.colorSchemes.schedulingMode = mode; }
    function locate(): void { LocationService.geolocateAndApply(); }
    function later(seconds: int): void { Time.timestamp += seconds; }
    function update(): void { LocationService.update(); }
    function state(): string {
      return JSON.stringify({
        "configured": Settings.data.location.name,
        "ready": LocationService.coordinatesReady,
        "latitude": LocationService.coordinatesReady ? LocationService.stableLatitude : "",
        "temperature": LocationService.data.weather ? LocationService.data.weather.current_weather.temperature : null,
        "stable": LocationService.stableName + LocationService.stableLatitude + LocationService.stableLongitude,
        "days": LocationService.data.weather ? LocationService.data.weather.daily.time.length : 0,
        "busy": LocationService.busy
      });
    }
''', 'import qs.Commons\nimport qs.Services.Location')


def forecast(latitude, temperature):
    return {'latitude': latitude, 'longitude': 10,
            'current_weather': {'temperature': temperature, 'windspeed': 1, 'weathercode': 0, 'is_day': 1},
            'daily': {'time': ['2026-12-25'], 'weathercode': [0], 'temperature_2m_max': [1],
                      'temperature_2m_min': [0], 'sunrise': ['2026-12-25T08:00'], 'sunset': ['2026-12-25T16:00']}}


# A place as an earlier run saved it
ALPHA = {'name': 'Alpha', 'latitude': '11', 'longitude': '10', 'weatherLastFetch': 900, 'weather': forecast(11, 1)}


def geocoded(latitude):
    return [{'lat': str(latitude), 'lon': '10'}]


class Pending:
    def __init__(self, url):
        parts = urlsplit(url)
        self.kind = parts.path.split('/')[1]
        self.query = {key: value[0] for key, value in parse_qs(parts.query).items()}
        self.taken = False
        self.released, self.finished = threading.Event(), threading.Event()

    def answer(self, body, status=200):
        self.status, self.body = status, json.dumps(body).encode()
        self.released.set()
        if not self.finished.wait(20):
            raise AssertionError(f'the {self.kind} answer was not sent')


class Services(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        self.requests = []
        super().__init__(('127.0.0.1', 0), Handler)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        pending = Pending(self.path)
        self.server.requests.append(pending)
        pending.released.wait()
        try:
            self.send_response(pending.status)
            self.end_headers()
            self.wfile.write(pending.body)
        except OSError:
            pass  # The shell gave this request up.
        finally:
            pending.finished.set()

    def log_message(self, *args):
        pass


class Location(unittest.TestCase):
    def started(self, name='', weather=True, cache=None, change=lambda source: source, loaded=True, locker=False,
                readable=True):
        self.server = Services()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        context = service_fixture('location')
        self.fixture = fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        source = (ROOT / SERVICE).read_text()
        for host, kind in HOSTS.items():
            self.assertEqual(source.count(host), 1)
            source = source.replace(host, f'http://127.0.0.1:{self.server.server_port}/{kind}')
        fixture.write(SERVICE, change(source))
        fixture.write('Commons/Settings.qml', singleton(SETTINGS % (
            fixture.work, str(loaded).lower(), str(locker).lower(), str(readable).lower(), name, str(weather).lower())))
        fixture.write('Commons/Time.qml', singleton('property double timestamp: 1000\nproperty date now: new Date()'))
        self.cache = Path(fixture.work / 'location.json')
        if cache:
            self.cache.write_text(json.dumps(cache))
        fixture.start(PROBE)
        fixture.state()

    def request(self, kind, **query):
        def find():
            for pending in self.server.requests:
                if not pending.taken and pending.kind == kind and query.items() <= pending.query.items():
                    pending.taken = True
                    return pending
        return self.fixture.wait(find, f'a {kind} request with {query}')

    def shown(self, what, **expected):
        def matches():
            state = self.fixture.state()
            return state if expected.items() <= state.items() else None
        return self.fixture.wait(matches, f'{what}: {expected}')

    def settle(self, name, latitude, temperature):
        self.fixture.call('name', name)
        self.request('geocode', q=name).answer(geocoded(latitude))
        self.request('forecast').answer(forecast(latitude, temperature))
        self.shown(name, ready=True, latitude=str(latitude), temperature=temperature, busy=False)

    def test_a_late_forecast_does_not_come_back_under_another_name(self):
        self.started()
        self.fixture.call('name', 'Alpha')
        self.request('geocode', q='Alpha').answer(geocoded(11))
        late = self.request('forecast')
        self.fixture.call('name', 'Beta')
        self.assertFalse(self.fixture.state()['ready'], 'the coordinates of Alpha are not those of Beta')
        late.answer(forecast(11, 1))
        beta = self.request('geocode', q='Beta')
        state = self.fixture.state()
        self.assertFalse(state['ready'])
        self.assertIsNone(state['temperature'])
        beta.answer(geocoded(22))
        self.request('forecast', latitude='22').answer(forecast(22, 2))
        self.shown('Beta', ready=True, latitude='22', temperature=2)
        self.fixture.wait(lambda: self.cache.exists() and json.loads(self.cache.read_text())['weather'], 'the saved cache')
        saved = json.loads(self.cache.read_text())
        self.assertEqual((saved['name'], saved['latitude']), ('Beta', '22'))

    def test_going_back_to_the_known_place_restores_it(self):
        self.started()
        self.settle('Alpha', 11, 1)
        self.fixture.call('name', 'Beta')
        late = self.request('geocode', q='Beta')
        state = self.fixture.state()
        self.assertFalse(state['ready'])
        self.assertIsNone(state['temperature'], 'the weather of Alpha is not shown for Beta')
        self.fixture.call('name', 'Alpha')
        self.shown('Alpha again', ready=True, latitude='11', temperature=1, busy=False)
        late.answer(geocoded(22))
        self.fixture.call('update')
        self.shown('still Alpha', configured='Alpha', ready=True, latitude='11', temperature=1, busy=False)
        self.assertEqual([pending.kind for pending in self.server.requests], ['geocode', 'forecast', 'geocode'])

    def test_a_late_address_does_not_replace_a_newer_choice(self):
        self.started()
        self.fixture.call('locate')
        late = self.request('address')
        self.fixture.call('name', 'Beta')
        beta = self.request('geocode', q='Beta')
        late.answer({'status': 'success', 'lat': 33, 'lon': 10, 'city': 'Gamma', 'country': 'G'})
        beta.answer(geocoded(22))
        self.request('forecast', latitude='22').answer(forecast(22, 2))
        self.shown('Beta', configured='Beta', ready=True, latitude='22', temperature=2)

    def test_locating_sets_the_place_and_its_forecast(self):
        self.started()
        self.settle('Alpha', 11, 1)
        self.fixture.call('locate')
        self.request('address').answer({'status': 'success', 'lat': 33, 'lon': 10, 'city': 'Gamma', 'country': 'G'})
        self.shown('Gamma', configured='Gamma', ready=True, latitude='33', temperature=None)
        self.request('forecast', latitude='33').answer(forecast(33, 3))
        self.shown('its forecast', configured='Gamma', ready=True, temperature=3, busy=False)
        self.assertEqual([pending.kind for pending in self.server.requests],
                         ['geocode', 'forecast', 'address', 'forecast'], 'the found place is not looked up again')

    def saved(self, what, **expected):
        def matches():
            saved = json.loads(self.cache.read_text() or '{}') if self.cache.exists() else {}
            return saved if expected.items() <= saved.items() else None
        return self.fixture.wait(matches, f'{what}: {expected}')

    def test_clearing_the_location_deletes_the_saved_place(self):
        self.started()
        self.settle('Alpha', 11, 1)
        self.assertIsNotNone(self.saved('Alpha', name='Alpha', latitude='11')['weather'])
        self.fixture.call('name', '')
        self.saved('nothing', name='', latitude='', longitude='', weather=None, weatherLastFetch=0)
        self.shown('nothing', ready=False, temperature=None, stable='', busy=False)
        self.fixture.call('name', 'Alpha')
        self.request('geocode', q='Alpha').answer(geocoded(11))
        self.shown('Alpha, looked up again', ready=True, latitude='11')

    def nothing_saved(self):
        self.saved('nothing', name='', latitude='', longitude='', weather=None, weatherLastFetch=0)

    def test_a_name_cleared_during_auto_locate_goes_when_that_is_turned_off(self):
        self.started()
        self.settle('Alpha', 11, 1)
        self.saved('Alpha', name='Alpha')
        self.fixture.call('autoLocate', True)
        self.request('address')
        self.fixture.call('name', '')
        self.fixture.call('autoLocate', False)
        self.nothing_saved()

    def test_a_place_cleared_before_its_file_was_read_stays_away(self):
        closed = 'path: locationFile\n', 'path: Settings.cacheReadable ? locationFile : ""\n'
        self.started('Alpha', cache=ALPHA, readable=False, change=lambda source: source.replace(*closed))
        self.fixture.call('name', '')
        self.fixture.call('name', 'Alpha')
        self.fixture.call('cacheReadable')
        self.request('geocode', q='Alpha').answer(geocoded(12))
        self.shown('Alpha, looked up again', ready=True, latitude='12')

    def test_a_place_left_over_from_an_earlier_run_is_deleted(self):
        self.started('', cache=ALPHA)
        self.nothing_saved()

    def test_a_lock_screen_without_a_place_leaves_the_shared_file(self):
        self.started('Alpha', cache=ALPHA, locker=True, change=lambda source: source.replace('interval: 1000', 'interval: 1'))
        self.shown('the saved place', ready=True, latitude='11')
        self.fixture.call('name', '')
        self.shown('nothing', ready=False, stable='')
        self.fixture.call('name', 'Beta')
        self.request('geocode', q='Beta')
        self.assertEqual(json.loads(self.cache.read_text())['name'], 'Alpha')

    def test_another_place_keeps_the_known_one_until_it_is_found(self):
        self.started()
        self.settle('Alpha', 11, 1)
        self.saved('Alpha', name='Alpha', latitude='11')
        self.fixture.call('name', 'Beta')
        beta = self.request('geocode', q='Beta')
        self.assertEqual(json.loads(self.cache.read_text())['name'], 'Alpha')
        beta.answer(geocoded(22))
        self.saved('Beta', name='Beta', latitude='22', weather=None)

    def test_settings_that_are_read_late_keep_the_saved_place(self):
        self.started('', cache=ALPHA, loaded=False)
        self.assertFalse(self.fixture.state()['ready'])
        self.fixture.call('name', 'Alpha')
        self.fixture.call('settingsLoaded')
        self.shown('the saved place', ready=True, latitude='11', temperature=1, busy=False)
        self.assertEqual(self.server.requests, [])

    def test_a_cached_position_is_ready_without_a_forecast(self):
        self.started('Alpha', weather=False, cache={'name': 'Alpha', 'latitude': '11', 'longitude': '10',
                                                    'weatherLastFetch': 0, 'weather': None})
        self.shown('the cached position', ready=True, latitude='11', temperature=None)
        self.assertEqual(self.server.requests, [])

    def test_a_cached_forecast_is_read_back(self):
        self.started('Alpha', cache={'name': 'Alpha', 'latitude': '11', 'longitude': '10',
                                     'weatherLastFetch': 900, 'weather': forecast(11, 1)})
        self.shown('the cached forecast', ready=True, latitude='11', temperature=1, days=1)
        self.assertEqual(self.server.requests, [])

    def test_an_unusable_answer_is_not_shown_and_is_asked_again(self):
        self.started()
        self.fixture.call('name', 'Alpha')
        self.request('geocode').answer(geocoded(11))
        self.request('forecast').answer({'latitude': 11, 'longitude': 10})
        self.shown('no forecast', ready=True, latitude='11', temperature=None, busy=False)
        self.fixture.call('update')
        self.request('forecast').answer(forecast(11, 1))
        self.shown('the usable forecast', temperature=1)

    def test_a_silent_connection_is_given_up(self):
        # Only the length of the wait is changed.
        self.started(change=lambda source: source.replace('id: requestDeadline\n    interval: 30 * 1000',
                                                          'id: requestDeadline\n    interval: 500'))
        self.fixture.call('name', 'Alpha')
        self.request('geocode').answer(geocoded(11))
        self.request('forecast')
        self.shown('the request was given up', ready=True, temperature=None, busy=False)
        self.fixture.call('update')
        self.request('forecast').answer(forecast(11, 1))
        self.shown('the next answer', temperature=1)

    def test_a_dark_mode_schedule_sends_no_weather_request_while_weather_is_off(self):
        self.started(weather=False)
        self.fixture.call('schedule', 'location')
        self.fixture.call('name', 'Alpha')
        self.request('geocode', q='Alpha').answer(geocoded(11))
        self.shown('the coordinates it needs', ready=True, latitude='11', temperature=None, busy=False)
        self.fixture.call('schedule', 'off')
        self.fixture.call('schedule', 'location')
        self.fixture.call('later', 3600)
        self.fixture.call('update')
        self.assertFalse(self.fixture.state()['busy'])
        self.fixture.call('name', 'Beta')
        self.request('geocode', q='Beta').answer(geocoded(22))
        self.shown('Beta', ready=True, latitude='22', temperature=None, busy=False)
        self.assertEqual([pending.kind for pending in self.server.requests], ['geocode', 'geocode'])

    def test_turning_weather_off_drops_its_request(self):
        self.started(weather=True)
        self.fixture.call('schedule', 'location')
        self.fixture.call('name', 'Alpha')
        self.request('geocode').answer(geocoded(11))
        self.request('forecast')
        self.fixture.call('weather', 'false')
        self.assertFalse(self.fixture.state()['busy'])

    def test_a_failed_address_looks_nothing_else_up(self):
        self.started(weather=False)
        self.fixture.call('name', 'Alpha')
        self.request('geocode').answer([])
        self.shown('no such place', ready=False, busy=False)
        self.fixture.call('later', 3600)
        self.fixture.call('locate')
        self.request('address').answer({'status': 'fail'})
        self.shown('no address either', ready=False, busy=False)
        self.fixture.call('name', 'Beta')
        self.request('geocode', q='Beta')
        self.assertEqual([pending.kind for pending in self.server.requests], ['geocode', 'address', 'geocode'])

    def test_a_failed_address_continues_what_it_held_up(self):
        self.started(weather=False)
        self.fixture.call('name', 'Alpha')
        self.request('geocode', q='Alpha').answer([])
        self.shown('no such place', ready=False, busy=False)
        self.fixture.call('later', 3600)
        self.fixture.call('locate')
        address = self.request('address')
        self.fixture.call('update')
        address.answer({'status': 'fail'})
        self.request('geocode', q='Alpha').answer(geocoded(11))
        self.shown('Alpha', ready=True, latitude='11', busy=False)

    def test_locating_does_not_interrupt_a_lookup(self):
        self.started(weather=False)
        self.fixture.call('name', 'Alpha')
        alpha = self.request('geocode', q='Alpha')
        self.fixture.call('locate')
        alpha.answer(geocoded(11))
        self.shown('Alpha', configured='Alpha', ready=True, latitude='11', busy=False)
        self.assertEqual([pending.kind for pending in self.server.requests], ['geocode'])


if __name__ == '__main__':
    unittest.main()
