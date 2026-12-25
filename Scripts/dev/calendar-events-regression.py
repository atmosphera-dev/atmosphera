#!/usr/bin/env python3
"""Exercise a real, private EDS calendar and the shell's snapshot consumer."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import sys
import tempfile
import time

from fixture_profile import without_shell_overrides
from fixtures.source_delivery import link_or_copy
from fixtures.event_session import private_session


SOURCE = Path(__file__).resolve().parents[2]
UID = "atmosphera-eds-fixture-event"
CALENDAR = "event-subscription-test"


def mutate(action):
    import gi
    gi.require_version("ECal", "2.0")
    gi.require_version("EDataServer", "1.2")
    from gi.repository import ECal, EDataServer, ICalGLib

    registry = EDataServer.SourceRegistry.new_sync(None)
    if action == "add-source":
        source = EDataServer.Source.new_with_uid(CALENDAR)
        source.set_display_name("Subscription fixture")
        source.get_extension(EDataServer.SOURCE_EXTENSION_CALENDAR).set_backend_name("local")
        assert registry.commit_source_sync(source)
        return
    if action == "remove-source":
        assert registry.ref_source(CALENDAR).remove_sync()
        return

    source = registry.ref_source(CALENDAR) if action == "add-outside" else registry.ref_default_calendar()
    client = ECal.Client.connect_sync(source, ECal.ClientSourceType.EVENTS, 5, None)
    flags = ECal.OperationFlags.NONE
    if action == "remove":
        assert client.remove_object_sync(UID, None, ECal.ObjModType.ALL, flags)
    elif action == "modify":
        ok, component = client.get_object_sync(UID)
        assert ok
        component.set_summary("EDS changed")
        assert client.modify_object_sync(component, ECal.ObjModType.ALL, flags)
    elif action in ("add", "add-outside"):
        start = datetime.now(timezone.utc)
        summary = "EDS original"
        if action == "add-outside":
            start += timedelta(days=60)
            summary = "EDS outside defaults"
        end = start + timedelta(hours=1)
        component = ICalGLib.Component.new_from_string(
            f"BEGIN:VEVENT\r\nUID:{UID}\r\nSUMMARY:{summary}\r\n"
            f"DTSTART:{start:%Y%m%dT%H%M%SZ}\r\nDTEND:{end:%Y%m%dT%H%M%SZ}\r\nEND:VEVENT\r\n")
        assert client.create_object_sync(component, flags)[0]
    else:
        raise ValueError(action)


def check_units():
    from calendar_rows import ICalGLib, event_time, range_query, rows_for
    from calendar_watch import parse_request

    assert parse_request(b'{"id":1,"start":1,"end":2}') == (1, 1, 2)
    for invalid in (b'[]', b'{"id":1,"start":2,"end":2}', b'{"id":true,"start":1,"end":2}'):
        try:
            parse_request(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Accepted invalid range: {invalid!r}")
    assert "19700101T000000Z" in range_query(0, 86400)
    zone = ICalGLib.Timezone.new()
    timezone_component = ICalGLib.Component.new_from_string(
        "BEGIN:VTIMEZONE\r\nTZID:Fixture-Custom\r\nBEGIN:STANDARD\r\nDTSTART:19700101T000000\r\n"
        "TZOFFSETFROM:-0500\r\nTZOFFSETTO:-0500\r\nTZNAME:Fixture\r\nEND:STANDARD\r\nEND:VTIMEZONE\r\n")
    assert zone.set_component(timezone_component)
    custom_time = ICalGLib.Time.new_from_string("20261214T090000")
    custom_time.set_timezone(zone)
    assert event_time(custom_time) == int(datetime(2026, 12, 14, 14, tzinfo=timezone.utc).timestamp())
    calendar = {"uid": "unit", "name": "Unit"}
    recurring = ICalGLib.Component.new_from_string(
        "BEGIN:VEVENT\r\nUID:recurring\r\nSUMMARY:Recurring\r\n"
        "DTSTART:20260101T090000Z\r\nDTEND:20260101T100000Z\r\n"
        "RRULE:FREQ=DAILY;COUNT=4\r\nEXDATE:20260102T090000Z\r\nEND:VEVENT\r\n")
    start = int(datetime(2026, 1, 2, tzinfo=timezone.utc).timestamp())
    expected = [start + 86400 + 9 * 3600, start + 2 * 86400 + 9 * 3600]
    rows = rows_for(None, [recurring], calendar, start, start + 3 * 86400)
    assert [row["start"] for row in rows] == expected, rows
    assert [row["end"] - row["start"] for row in rows] == [3600, 3600], rows
    assert [row["allDay"] for row in rows] == [False, False], rows
    check_all_day_rows(rows_for, ICalGLib, calendar)
    check_skipped_midnight(rows_for, ICalGLib, calendar)


def check_skipped_midnight(rows_for, ICalGLib, calendar):
    """Santiago's clocks go from 23:59 to 01:00 on September 6. That day still ends at the next midnight."""
    from calendar_rows import next_midnight

    previous = os.environ.get("TZ")
    os.environ["TZ"] = "America/Santiago"
    time.tzset()
    try:
        first, second, third = (int(datetime(2026, 9, day).timestamp()) for day in (5, 6, 7))
        assert datetime.fromtimestamp(second).hour == 1, "this day was expected to start at one"
        assert [next_midnight(first), next_midnight(second)] == [second, third]
        component = ICalGLib.Component.new_from_string(
            "BEGIN:VEVENT\r\nUID:skipped\r\nSUMMARY:Skipped\r\nDTSTART;VALUE=DATE:20260906\r\nEND:VEVENT\r\n")
        rows = [(row["start"], row["end"], row["allDay"]) for row in rows_for(None, [component], calendar, first, third)]
        assert rows == [(second, third, True)], rows
    finally:
        if previous is None:
            del os.environ["TZ"]
        else:
            os.environ["TZ"] = previous
        time.tzset()


def check_all_day_rows(rows_for, ICalGLib, calendar):
    """Only dates make an all-day event, and it ends at the midnight after its last day."""
    def rows(*lines):
        component = ICalGLib.Component.new_from_string(
            "\r\n".join(("BEGIN:VEVENT", "UID:days", "SUMMARY:Days", *lines, "END:VEVENT", "")))
        first, last = (int(datetime(2026, 3, day).timestamp()) for day in (1, 31))
        return [(row["start"], row["end"], row["allDay"]) for row in rows_for(None, [component], calendar, first, last)]

    def day(date):
        return int(datetime(2026, 3, date).timestamp())

    # America/Los_Angeles changes its clocks on March 8.
    one, three = [(day(8), day(9), True)], [(day(7), day(10), True)]
    for lines, expected in (
        (("DTSTART;VALUE=DATE:20260308", "DTEND;VALUE=DATE:20260309"), one),
        (("DTSTART;VALUE=DATE:20260308",), one),
        (("DTSTART;VALUE=DATE:20260308", "DTEND;VALUE=DATE:20260308"), one),
        (("DTSTART;VALUE=DATE:20260307", "DTEND;VALUE=DATE:20260310"), three),
        (("DTSTART:20260308T000000", "DTEND:20260309T000000"), [(day(8), day(9), False)]),
        (("DTSTART;VALUE=DATE:20260307", "DTEND;VALUE=DATE:20260308", "RRULE:FREQ=DAILY;COUNT=3"),
         [(day(date), day(date + 1), True) for date in (7, 8, 9)]),
    ):
        assert rows(*lines) == expected, (lines, rows(*lines), expected)


def verify_owner_eof():
    command = ["python3", "-B", str(SOURCE / "Scripts/python/src/calendar/calendar-events.py"), "--watch"]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as helper:
        now = int(datetime.now(timezone.utc).timestamp())
        helper.stdin.write(json.dumps({"id": 7, "start": now, "end": now + 86400}).encode())
        helper.stdin.flush()
        helper.stdin.write(b"\n")
        helper.stdin.flush()
        with selectors.DefaultSelector() as selector:
            selector.register(helper.stdout, selectors.EVENT_READ)
            if not selector.select(15):
                helper.kill()
                raise AssertionError("No initial EDS snapshot")
        receipt = json.loads(helper.stdout.readline())
        assert receipt["id"] == 7 and isinstance(receipt["events"], list), receipt
        helper.stdin.close()
        try:
            assert helper.wait(timeout=10) == 0
        except subprocess.TimeoutExpired:
            helper.kill()
            raise


def run_fixture(work):
    shell = work / "source"
    shutil.copytree(SOURCE, shell, copy_function=link_or_copy,
                    ignore=shutil.ignore_patterns(".git", ".qmlls.ini", ".envrc", "__pycache__"))
    fixture = shell / "calendar-events-test.qml"
    shutil.copyfile(shell / "Scripts/dev/fixtures/CalendarEventsRegression.qml", fixture)
    for name in ("r", "home", "config", "cache", "data", "state"):
        (work / name).mkdir(mode=0o700)
    settings = json.loads((shell / "Configs/defaults.json").read_text())
    settings["location"]["showCalendarEvents"] = True
    config = work / "config/atmosphera"
    config.mkdir()
    (config / "settings.json").write_text(json.dumps(settings))
    wayland = Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ["WAYLAND_DISPLAY"]
    env = dict(without_shell_overrides(), HOME=str(work / "home"),
               PYTHONPATH=str(SOURCE / "Scripts/python/src/calendar"),
               XDG_CONFIG_HOME=str(work / "config"), XDG_CACHE_HOME=str(work / "cache"),
               XDG_DATA_HOME=str(work / "data"), XDG_STATE_HOME=str(work / "state"),
               XDG_RUNTIME_DIR=str(work / "r"), QT_QPA_PLATFORM="wayland", WAYLAND_DISPLAY=str(wayland),
               CALENDAR_EVENT_FIXTURE=str(Path(__file__).resolve()))
    command = private_session(work / "r", ["timeout", "30", "qs", "-p", str(fixture), "--no-color"], activate=True)
    result = subprocess.run(command, cwd=shell, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, timeout=35)
    assert result.returncode == 0 and "CALENDAR_EVENTS: PASS" in result.stdout, result.stdout
    assert "ReferenceError" not in result.stdout and "TypeError" not in result.stdout, result.stdout
    command = private_session(work / "r", ["python3", "-B", __file__, "--eof"], activate=True)
    subprocess.run(command, cwd=shell, env=env, check=True, timeout=30)


def main():
    if sys.argv[1:] == ["--eof"]:
        check_units()
        verify_owner_eof()
    elif sys.argv[1:2] == ["--mutate"]:
        mutate(sys.argv[2])
    else:
        with tempfile.TemporaryDirectory(prefix="eds-") as directory:
            run_fixture(Path(directory))
        print("EDS calendar add/modify/remove, roster, range, Khal timer and owner EOF: PASS")


if __name__ == "__main__":
    main()
