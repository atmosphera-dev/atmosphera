"""Convert EDS components into Atmosphera calendar snapshots."""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import gi

gi.require_version("ECal", "2.0")
gi.require_version("EDataServer", "1.2")
# ECal selects the libical-glib ABI it was built against.
from gi.repository import ECal, EDataServer, ICalGLib


def enabled_sources(registry):
    return registry.list_enabled(EDataServer.SOURCE_EXTENSION_CALENDAR)


def calendar_record(source):
    return {"uid": source.get_uid(), "name": source.get_display_name(), "enabled": True}


def range_query(start, end):
    first, last = (datetime.fromtimestamp(value, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                   for value in (start, end))
    return f'(occur-in-time-range? (make-time "{first}") (make-time "{last}"))'


def event_time(value):
    if value is None or value.is_null_time():
        return None
    day = (value.get_year(), value.get_month(), value.get_day())
    if value.is_date():
        return int(datetime(*day).timestamp())
    zone = None
    if value.is_utc():
        zone = timezone.utc
    elif value.get_timezone() and value.get_timezone().get_tzid():
        tzid = value.get_timezone().get_tzid().removeprefix("/freeassociation.sourceforge.net/")
        try:
            zone = ZoneInfo(tzid)
        except ZoneInfoNotFoundError:
            return value.as_timet_with_zone(value.get_timezone())
    return int(datetime(*day, value.get_hour(), value.get_minute(), value.get_second(), tzinfo=zone).timestamp())


def next_midnight(start):
    """Epoch seconds at which the local day of `start` ends, also when clocks skip a midnight."""
    return int(datetime.combine(date.fromtimestamp(start) + timedelta(days=1), time()).timestamp())


def event_end(start, ends, all_day):
    """Epoch seconds at which an event ends. Without an end, an all-day event lasts its one day."""
    end = event_time(ends)
    if all_day and (end is None or end <= start):
        return next_midnight(start)
    return start + 3600 if end is None else end


def serialize_event(component, calendar, starts, ends):
    start = event_time(starts)
    if start is None:
        return None
    all_day = bool(starts.is_date())
    return {"calendar": calendar["name"], "calendar_uid": calendar["uid"],
            "uid": component.get_uid() or "", "summary": component.get_summary() or "(No title)",
            "start": start, "end": event_end(start, ends, all_day), "allDay": all_day,
            "location": component.get_location() or "", "description": component.get_description() or ""}


def rows_for(client, components, calendar, start, end, cancellable=None):
    rows = []
    utc = ICalGLib.Timezone.get_utc_timezone()
    interval_start = ICalGLib.Time.new_from_timet_with_zone(start, False, utc)
    interval_end = ICalGLib.Time.new_from_timet_with_zone(end, False, utc)
    default_zone = ECal.util_get_system_timezone() or utc
    replacements = {(item.get_uid(), event_time(item.get_recurrenceid())) for item in components}

    def add_occurrence(item, starts, ends, _data, _cancel):
        row = serialize_event(item, calendar, starts, ends)
        if row and (row["uid"], row["start"]) not in replacements:
            rows.append(row)
        return True

    def resolve_timezone(tzid, _data, cancel):
        ok, zone = client.get_timezone_sync(tzid, cancel)
        return zone if ok else None

    for component in components:
        if ECal.util_component_has_recurrences(component):
            if not ECal.recur_generate_instances_sync(
                component, interval_start, interval_end, add_occurrence, None,
                resolve_timezone, None, default_zone, cancellable
            ):
                raise RuntimeError("Could not expand recurring calendar events")
        else:
            row = serialize_event(component, calendar, component.get_dtstart(), component.get_dtend())
            if row:
                rows.append(row)
    return rows
