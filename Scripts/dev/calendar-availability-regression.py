#!/usr/bin/env python3
"""The real CalendarService while events are switched and providers come and go."""
from datetime import datetime
import importlib.util
import json
import os
import shutil
import subprocess
import unittest
from unittest.mock import patch

import dbus.bus

from service_fixture import ROOT, probe, service_fixture, singleton


EDS_NAME = 'org.gnome.evolution.dataserver.Sources5'
SCRIPTS = 'Scripts/python/src/calendar'
SETTINGS = '''property string cacheDir: "%s/"
property QtObject data: QtObject {
  property QtObject location: QtObject { property var showCalendarEvents: %s }
}'''
PROBE = probe('''
    function events(shown: bool): void { Settings.data.location.showCalendarEvents = shown; }
    function openCalendar(): void { CalendarService.setEventRange(probe, Date.now(), Date.now() + 40 * 86400000 + probe.opened++); }
    function state(): string {
      return JSON.stringify({
        "available": CalendarService.available,
        "loading": CalendarService.loading,
        "events": CalendarService.events.map(event => event.summary),
        "days": CalendarService.events.map(event => [event.start, event.end, event.allDay]),
        "calendars": CalendarService.calendars.map(calendar => calendar.name ?? calendar)
      });
    }
''', 'import qs.Commons\nimport qs.Services.Location', '  property int opened: 0\n')
KHAL = '''#!/bin/sh
[ "$1" = printcalendars ] && echo listed >> "$WORK/khal-listed" && echo "Khal calendar"
[ "$1" = list ] || exit 0
[ -e "$WORK/stall-khal" ] && echo $$ >> "$WORK/khal-stalled" && exec /usr/bin/sleep 1000
echo '[{"repeat-pattern": "", "uid": "k", "calendar": "Khal calendar", "title": "Khal event", "start-long-full": "2026-12-25 10:00", "end-long-full": "2026-12-25 11:00", "location": "", "description": ""}]'
'''
# Stands between the shell and /bin/sh, to finish one provider's check when asked.
SHELL = '''#!/bin/sh
case "$2" in *khal*) while [ -e "$WORK/hold-khal" ]; do sleep 0.05; done ;; esac
/bin/sh "$@"
code=$?
case "$2" in *khal*) echo "$code" >> "$WORK/khal-checked" ;; *) echo "$code" >> "$WORK/eds-checked" ;; esac
exit $code
'''
# Lists what khal 0.11.4 and later list for these events: only the fields asked for,
# the all-day field as text, and the last day of an all-day event as its end.
KHAL_DAYS = '''#!/usr/bin/env python3
import json, sys
def event(uid, start, end, all_day):
    return {"repeat-pattern": "", "uid": uid, "calendar": "Khal calendar", "title": uid, "start-long-full": start,
            "end-long-full": end, "all-day": all_day, "location": "", "description": ""}
if sys.argv[1] == "printcalendars":
    print("Khal calendar")
elif sys.argv[1] == "list":
    fields = [sys.argv[i + 1] for i, word in enumerate(sys.argv) if word == "--json"]
    one = event("One day", "2026-03-08 00:00", "2026-03-08 00:00", "True")
    three = event("Three days", "2026-03-07 00:00", "2026-03-09 00:00", "True")
    timed = event("Midnight to midnight", "2026-03-08 00:00", "2026-03-09 00:00", "False")
    for day in ([three], [three, one, timed], [three]):
        print(json.dumps([{key: row[key] for key in row if key in fields} for row in day]))
'''
# What the shell keeps from its last run. Older versions didn't save allDay.
SAVED = {'summary': 'Saved event', 'start': 1772956800, 'end': 1773039600}
STUBBORN = '''import os, signal, time
work = os.environ["WORK"]
if os.path.exists(work + "/stall-khal"):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    with open(work + "/khal-stalled", "a") as log:
        log.write(f"{os.getpid()}\\n")
    time.sleep(1000)
'''
KHAL_EVENTS = '''import json
print(json.dumps([{"repeat-pattern": "", "uid": "k", "calendar": "Khal calendar", "title": "Khal event",
                   "start-long-full": "2026-12-25T10:00:00", "end-long-full": "2026-12-25T11:00:00",
                   "location": "", "description": ""}]))
'''
CHECK_EDS = '''import os, time
work = os.environ["WORK"]
while os.path.exists(work + "/hold-eds"):
    time.sleep(0.05)
print("available" if os.path.exists(work + "/eds") else "unavailable: not installed")
'''
EDS_EVENTS = '''import json, os, sys
for line in sys.stdin:
    with open(os.environ["WORK"] + "/eds-asked", "a") as log:
        log.write("asked\\n")
    print(json.dumps({"id": json.loads(line)["id"], "calendars": [{"uid": "e", "name": "EDS calendar"}],
                      "events": [{"uid": "e", "summary": "EDS event", "start": 1, "end": 2}]}), flush=True)
'''


class Calendar(unittest.TestCase):
    def started(self, shown, *present, prepare=lambda fixture: None):
        context = service_fixture('calendar')
        self.fixture = fixture = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        # Only these programs exist, so that the machine's own khal is not found.
        for name in ('python3', 'qs'):
            (fixture.bin / name).symlink_to(shutil.which(name))
        bus = subprocess.Popen(['dbus-daemon', '--session', '--nofork', '--print-address'], stdout=subprocess.PIPE, text=True)
        self.addCleanup(bus.stdout.close)
        self.addCleanup(bus.wait)
        self.addCleanup(bus.terminate)
        self.address = bus.stdout.readline().strip()
        environment = patch.dict(os.environ, PATH=str(fixture.bin), DBUS_SESSION_BUS_ADDRESS=self.address)
        environment.start()
        self.addCleanup(environment.stop)
        fixture.program('sh', SHELL)
        fixture.program('sleep', '#!/bin/sh\nexec /usr/bin/sleep "$@"\n')
        for name in present:
            self.install(name)
        for name, body in {'khal-events.py': KHAL_EVENTS, 'check-calendar.py': CHECK_EDS, 'calendar-events.py': EDS_EVENTS}.items():
            fixture.write(f'{SCRIPTS}/{name}', body)
        fixture.copy('Services/Location/CalendarService.qml',
                     *(f'Services/Location/Calendar/{path.name}' for path in (ROOT / 'Services/Location/Calendar').iterdir()))
        fixture.write('Services/System/Unused.qml', singleton(''))
        fixture.write('Commons/Settings.qml', singleton(SETTINGS % (fixture.work, str(shown).lower())))
        fixture.write('Commons/Time.qml', singleton('property date now: new Date()'))
        prepare(fixture)
        fixture.start(PROBE)
        fixture.state()

    def started_stalled(self, change=lambda source: source):
        """The real query helper, waiting for a khal that never answers."""
        with patch.dict(os.environ):
            os.environ.pop('XDG_CONFIG_HOME', None)
            self.started(False, 'khal', 'stall-khal', prepare=lambda fixture: self.real_khal_query(fixture, change))
        self.fixture.call('events', 'true')
        self.fixture.wait(lambda: self.fixture.lines('khal-stalled'), 'a khal that does not answer')
        return int(self.fixture.lines('khal-stalled')[0])

    def real_khal_query(self, fixture, change=lambda source: source):
        fixture.copy(f'{SCRIPTS}/khal-events.py')
        query = 'Services/Location/Calendar/EventQuery.qml'
        fixture.write(query, change((ROOT / query).read_text()))
        config = fixture.work / '.config/khal/config'
        config.parent.mkdir(parents=True)
        config.write_text('longdatetimeformat = %Y-%m-%d %H:%M\n')

    def ended(self, pid):
        self.fixture.wait(lambda: not os.path.exists(f'/proc/{pid}'), f'the end of khal {pid}')

    def install(self, name):
        if name == 'khal':
            self.fixture.program('khal', KHAL)
        else:
            (self.fixture.work / name).touch()

    def remove(self, name):
        (self.fixture.work / name).unlink()

    def shown(self, what, **expected):
        def matches():
            state = self.fixture.state()
            return state if expected.items() <= state.items() else None
        return self.fixture.wait(matches, f'{what}: {expected}')

    def checked(self, name, times):
        self.fixture.wait(lambda: len(self.fixture.lines(f'{name}-checked')) >= times, f'{times} checks for {name}')

    def test_turning_events_on_fills_the_calendar_and_off_empties_it(self):
        self.started(False, 'khal')
        self.assertFalse(self.fixture.state()['available'])
        self.fixture.call('events', 'true')
        self.shown('events', available=True, events=['Khal event'], calendars=['Khal calendar'])
        self.fixture.call('events', 'false')
        self.shown('nothing', available=False, events=[], calendars=[])
        self.fixture.call('events', 'true')
        self.shown('events again', available=True, events=['Khal event'], calendars=['Khal calendar'])

    def test_khal_says_which_events_last_whole_days(self):
        def prepare(fixture):
            fixture.program('khal', KHAL_DAYS)
            self.real_khal_query(fixture)

        def day(date):
            return int(datetime(2026, 3, date).timestamp())

        with patch.dict(os.environ):
            os.environ.pop('XDG_CONFIG_HOME', None)
            self.started(True, prepare=prepare)
        self.shown('its days', events=['Three days', 'One day', 'Midnight to midnight'],
                   days=[[day(7), day(10), True], [day(8), day(9), True], [day(8), day(9), False]])

    def started_with_saved(self, *events):
        """No provider answers, so what is shown can only come from the last run."""
        saved = {'cachedEvents': events, 'cachedCalendars': [{'name': 'Saved calendar'}], 'lastUpdate': '2026-12-24T12:00:00.000Z'}
        self.started(True, prepare=lambda fixture: (fixture.work / 'calendar.json').write_text(json.dumps(saved)))
        for name in ('khal', 'eds'):
            self.checked(name, 1)

    def test_events_of_the_last_run_are_shown_at_once(self):
        self.started_with_saved({**SAVED, 'allDay': True})
        self.shown('them', events=['Saved event'], calendars=['Saved calendar'],
                   days=[[SAVED['start'], SAVED['end'], True]])

    def test_events_saved_without_all_day_wait_for_a_refresh(self):
        self.started_with_saved({**SAVED, 'allDay': True}, SAVED)
        # The calendars come from the same file, after the events.
        self.shown('no events', events=[], calendars=['Saved calendar'])
        self.install('khal')
        self.fixture.call('openCalendar')
        self.shown('the refresh', events=['Khal event'], calendars=['Khal calendar'])

    def test_settings_that_are_read_later_turn_events_on(self):
        self.started('undefined', 'khal')
        self.assertFalse(self.fixture.state()['available'])
        self.fixture.call('events', 'true')
        self.shown('events', available=True, events=['Khal event'])
        self.assertNotIn('Unable to assign', self.fixture.log.read_text())

    def test_a_check_that_ends_after_events_were_turned_off_does_not_turn_them_on(self):
        self.started(True, 'eds', 'hold-eds')
        self.checked('khal', 1)
        self.fixture.call('events', 'false')
        self.remove('hold-eds')
        self.checked('eds', 1)
        # A full round after it: turning events on asks again and is answered.
        self.assertFalse(self.fixture.state()['available'])
        self.fixture.call('openCalendar')
        self.shown('still nothing', available=False, events=[])
        self.fixture.call('events', 'true')
        self.shown('events', available=True, events=['EDS event'])

    def test_evolution_data_server_appears(self):
        self.started(True)
        self.checked('khal', 1)
        self.checked('eds', 1)
        self.assertFalse(self.fixture.state()['available'])
        self.install('eds')
        server = dbus.bus.BusConnection(self.address)
        self.addCleanup(server.close)
        server.request_name(EDS_NAME)
        self.shown('its events', available=True, events=['EDS event'], calendars=['EDS calendar'])

    def test_opening_a_calendar_finds_khal(self):
        self.started(True)
        self.checked('khal', 1)
        self.checked('eds', 1)
        self.assertFalse(self.fixture.state()['available'])
        self.install('khal')
        self.fixture.call('openCalendar')
        self.shown('its events', available=True, events=['Khal event'])

    def test_a_stalled_khal_does_not_outlive_events(self):
        stalled = self.started_stalled()
        self.fixture.call('events', 'false')
        self.shown('nothing', available=False, loading=False)
        self.ended(stalled)
        self.remove('stall-khal')
        self.fixture.call('events', 'true')
        self.shown('the next answer', available=True, loading=False, events=['Khal event'])

    def test_a_stalled_khal_does_not_hold_up_another_provider(self):
        self.started_stalled()
        self.fixture.call('events', 'false')
        (self.fixture.bin / 'khal').unlink()
        self.install('eds')
        self.fixture.call('events', 'true')
        self.shown('EDS', available=True, loading=False, events=['EDS event'])

    def test_a_stalled_khal_query_ends(self):
        # Only the length of the wait is changed.
        stalled = self.started_stalled(lambda source: source.replace('limit: 120 * 1000', 'limit: 1000'))
        self.remove('stall-khal')
        self.fixture.call('openCalendar')
        self.shown('the next answer', available=True, loading=False, events=['Khal event'])
        self.ended(stalled)

    def test_a_query_that_ignores_the_stop_does_not_hold_up_the_next(self):
        self.started(True, 'khal', 'stall-khal',
                     prepare=lambda fixture: fixture.write(f'{SCRIPTS}/khal-events.py', STUBBORN + KHAL_EVENTS))
        self.fixture.wait(lambda: self.fixture.lines('khal-stalled'), 'a query that does not end')
        self.remove('stall-khal')
        self.fixture.call('events', 'false')
        self.shown('nothing', available=False, loading=False)
        self.fixture.call('events', 'true')
        self.shown('the next answer', available=True, loading=False, events=['Khal event'])
        self.ended(int(self.fixture.lines('khal-stalled')[0]))

    def test_the_provider_in_use_stays(self):
        self.started(True, 'eds', 'khal', 'hold-khal')
        self.shown('EDS', available=True, events=['EDS event'], calendars=['EDS calendar'])
        self.remove('hold-khal')
        self.checked('khal', 1)
        asked = len(self.fixture.lines('eds-asked'))
        self.fixture.call('openCalendar')
        self.fixture.wait(lambda: len(self.fixture.lines('eds-asked')) > asked, 'the next request to EDS')
        self.shown('still EDS', available=True, events=['EDS event'], calendars=['EDS calendar'])
        self.assertEqual(self.fixture.lines('khal-listed'), [])


class KhalDays(unittest.TestCase):
    def converted(self, **event):
        source = ROOT / SCRIPTS / 'khal-events.py'
        spec = importlib.util.spec_from_file_location('khal_events', source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        row = module.convert_event(event, '%d.%m.%Y %H:%M')
        return row['start-long-full'], row['end-long-full'], row['all-day']

    def test_an_all_day_event_ends_after_its_last_day(self):
        days = {'start-long-full': '30.12.2026 00:00', 'end-long-full': '31.12.2026 00:00'}
        self.assertEqual(self.converted(**days, **{'all-day': 'True'}),
                         ('2026-12-30T00:00:00', '2027-01-01T00:00:00', True))
        self.assertEqual(self.converted(**days, **{'all-day': 'False'}),
                         ('2026-12-30T00:00:00', '2026-12-31T00:00:00', False))

    def test_missing_fields_stay_missing(self):
        self.assertEqual(self.converted(), ('', '', False))
        self.assertEqual(self.converted(**{'all-day': 'True'}), ('', '', True))


if __name__ == '__main__':
    unittest.main()
