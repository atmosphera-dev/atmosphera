.pragma library

function range(options) {
  const year = options?.year, month = options?.month;
  if (!Number.isInteger(year) || year < 1 || year > 9999 || !Number.isInteger(month) || month < 1 || month > 12)
    return null;
  const first = new Date(0);
  first.setFullYear(year, month - 1, 1);
  first.setHours(0, 0, 0, 0);
  const last = new Date(first);
  last.setFullYear(year, month, 1);
  last.setHours(0, 0, 0, 0);
  return {year, month, start: first.valueOf(), end: last.valueOf()};
}

function stringField(value) {
  return typeof value === "string" ? value : "";
}

function receipt(month, status, events) {
  const appointments = [];
  if (status === "ready") {
    for (const event of events) {
      const start = event?.start, end = event?.end;
      if (!Number.isFinite(start) || !Number.isFinite(end) || end < start)
        continue;
      const startsInMonth = start * 1000 >= month.start && start * 1000 < month.end;
      const crossesStart = start * 1000 < month.start && end * 1000 > month.start;
      if (!startsInMonth && !crossesStart)
        continue;
      appointments.push(Object.freeze({
        start, end,
        uid: stringField(event.uid),
        calendar: stringField(event.calendar),
        summary: stringField(event.summary),
        location: stringField(event.location),
        description: stringField(event.description)
      }));
    }
  }
  return Object.freeze({year: month.year, month: month.month, status, appointments: Object.freeze(appointments)});
}
