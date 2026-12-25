.pragma library

// Civil dates for the calendar. A day is a year, a zero-based month and a day of
// that month, always normalized once by localDate(). Days run from one local
// midnight to the next, so they can last 23 or 25 hours.

// Local midnight. Out-of-range months and days carry over. Unlike
// new Date(year, ...), years 1 to 99 mean what they say.
function localDate(year, month, day) {
  const date = new Date(2000, 0, 1);
  date.setFullYear(year, month, day);
  date.setHours(0, 0, 0, 0);
  return date;
}

function startOfDay(date) {
  return localDate(date.getFullYear(), date.getMonth(), date.getDate());
}

function dateKey(date) {
  const pad = (value, length) => String(value).padStart(length, "0");
  return pad(date.getFullYear(), 4) + "-" + pad(date.getMonth() + 1, 2) + "-" + pad(date.getDate(), 2);
}

// First day of the month `offset` months away.
function monthAt(year, month, offset) {
  const first = localDate(year, month + offset, 1);
  return {year: first.getFullYear(), month: first.getMonth()};
}

// The days one month view shows: whole weeks from firstDayOfWeek. `today` marks
// a day of this month only; days of the neighbouring months stay plain.
function gridDays(year, month, firstDayOfWeek, todayKey) {
  const first = localDate(year, month, 1), last = localDate(year, month + 1, 0);
  const before = (first.getDay() - firstDayOfWeek + 7) % 7;
  const count = Math.ceil((before + last.getDate()) / 7) * 7, days = [];
  for (let i = 0; i < count; i++) {
    const date = localDate(year, month, 1 - before + i);
    const currentMonth = i >= before && i < before + last.getDate();
    days.push({
      year: date.getFullYear(), month: date.getMonth(), day: date.getDate(), currentMonth: currentMonth,
      today: currentMonth && dateKey(date) === todayKey
    });
  }
  return days;
}

// ISO week of the row starting at `day`: the week its Thursday belongs to. The
// arithmetic is in UTC so that clock changes cannot shift a week.
function isoWeek(day, firstDayOfWeek) {
  const thursday = new Date(0);
  thursday.setUTCFullYear(day.year, day.month, day.day + (4 - firstDayOfWeek + 7) % 7);
  const newYear = new Date(0);
  newYear.setUTCFullYear(thursday.getUTCFullYear(), 0, 1);
  return 1 + Math.floor((thursday - newYear) / 604800000);
}

function weekNumbers(days, firstDayOfWeek) {
  return days.filter((day, i) => i % 7 === 0).map(day => isoWeek(day, firstDayOfWeek));
}

// Epoch seconds from this midnight to the next.
function dayRange(day) {
  return {
    start: localDate(day.year, day.month, day.day).getTime() / 1000,
    end: localDate(day.year, day.month, day.day + 1).getTime() / 1000
  };
}

// Whether an event has any time in the half-open range. An event without a
// duration belongs to the range it starts in.
function eventOverlaps(event, range) {
  const start = event?.start, end = event?.end;
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start)
    return false;
  return start < range.end && (end > range.start || start >= range.start);
}

function eventsForDay(events, day) {
  const range = dayRange(day);
  return events.filter(event => eventOverlaps(event, range));
}

// Whether the calendar gave the event dates instead of times. Only the provider
// knows: an event from midnight to midnight can have either.
function isAllDay(event) {
  return event.allDay === true;
}

// Whether each event says if it lasts whole days. Rows saved by an older version
// don't, and their times can't tell.
function areComplete(events) {
  return events.every(event => typeof event?.allDay === "boolean");
}

// An all-day event ends at the midnight after its last day.
function isMultiDay(event) {
  const last = isAllDay(event) ? Math.max(event.start, event.end - 1) : event.end;
  return startOfDay(new Date(event.start * 1000)).getTime() !== startOfDay(new Date(last * 1000)).getTime();
}

// MM/DD/YY, as gnome-calendar --date takes it.
function launchDate(day) {
  const pad = value => String(value).padStart(2, "0");
  return pad(day.month + 1) + "/" + pad(day.day) + "/" + pad(day.year % 100);
}
