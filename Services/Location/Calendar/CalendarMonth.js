.pragma library
.import "../../../Helpers/CalendarDate.js" as CalendarDate

function range(options) {
  const year = options?.year, month = options?.month;
  if (!Number.isInteger(year) || year < 1 || year > 9999 || !Number.isInteger(month) || month < 1 || month > 12)
    return null;
  return {
    year, month,
    start: CalendarDate.localDate(year, month - 1, 1).valueOf(),
    end: CalendarDate.localDate(year, month, 1).valueOf()
  };
}

function stringField(value) {
  return typeof value === "string" ? value : "";
}

function receipt(month, status, events) {
  const appointments = [];
  if (status === "ready") {
    const seconds = {start: month.start / 1000, end: month.end / 1000};
    for (const event of events) {
      if (!CalendarDate.eventOverlaps(event, seconds))
        continue;
      appointments.push(Object.freeze({
        start: event.start, end: event.end, allDay: CalendarDate.isAllDay(event),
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
