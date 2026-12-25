import QtQuick
import QtTest
import "../../../Helpers/CalendarDate.js" as CalendarDate
import "../../../Services/Location/Calendar/CalendarMonth.js" as Month

// calendar-date-regression.py runs this in America/Los_Angeles and in UTC.
TestCase {
  id: root
  name: "CalendarDate"

  readonly property bool losAngeles: new Date(2026, 0, 1).getTimezoneOffset() === 480 && new Date(2026, 6, 1).getTimezoneOffset() === 420

  function day(year, month, date) {
    return {
      year: year,
      month: month,
      day: date
    };
  }

  function seconds(year, month, date, hour, minute) {
    return new Date(year, month, date, hour || 0, minute || 0).getTime() / 1000;
  }

  function event(start, end, allDay) {
    return {
      start: start,
      end: end,
      allDay: allDay || false
    };
  }

  function keys(days) {
    return days.map(cell => CalendarDate.dateKey(CalendarDate.localDate(cell.year, cell.month, cell.day)));
  }

  function test_local_date_data() {
    return [
          {
            tag: "previous year",
            args: [2027, -1, 31],
            key: "2026-12-31"
          },
          {
            tag: "next year",
            args: [2026, 12, 2],
            key: "2027-01-02"
          },
          {
            tag: "leap day",
            args: [2028, 2, 0],
            key: "2028-02-29"
          },
          {
            tag: "century without one",
            args: [2100, 2, 0],
            key: "2100-02-28"
          },
          {
            tag: "first century",
            args: [99, 0, 1],
            key: "0099-01-01"
          }
        ];
  }

  function test_local_date(data) {
    const date = CalendarDate.localDate(...data.args);
    compare(CalendarDate.dateKey(date), data.key);
    compare(date.getHours(), 0);
    compare(CalendarDate.startOfDay(date).getTime(), date.getTime());
  }

  function test_month_navigation() {
    compare(CalendarDate.monthAt(2027, 0, -1), {
              year: 2026,
              month: 11
            });
    compare(CalendarDate.monthAt(2026, 11, 1), {
              year: 2027,
              month: 0
            });
    compare(CalendarDate.monthAt(99, 11, 1), {
              year: 100,
              month: 0
            });
  }

  function test_grid_spills_into_the_right_year() {
    const january = CalendarDate.gridDays(2027, 0, 1, "");
    compare(january.length, 35);
    compare(january[0], {
              year: 2026,
              month: 11,
              day: 28,
              currentMonth: false,
              today: false
            });
    const december = CalendarDate.gridDays(2026, 11, 0, "");
    compare(december[december.length - 1], {
              year: 2027,
              month: 0,
              day: 2,
              currentMonth: false,
              today: false
            });
  }

  function test_grid_is_whole_consecutive_weeks() {
    for (const [year, month] of [[2026, 1], [2028, 1], [2026, 2], [2026, 10], [1, 0]]) {
      for (let first = 0; first < 7; first++) {
        const days = CalendarDate.gridDays(year, month, first, "");
        compare(days.length % 7, 0);
        compare(CalendarDate.localDate(days[0].year, days[0].month, days[0].day).getDay(), first);
        compare(days.filter(cell => cell.currentMonth).length, CalendarDate.localDate(year, month + 1, 0).getDate());
        compare(new Set(keys(days)).size, days.length);
      }
    }
  }

  function test_today_marks_one_day_of_this_month() {
    const marked = CalendarDate.gridDays(2026, 11, 1, "2026-12-25").filter(cell => cell.today);
    compare(marked.length, 1);
    compare(marked[0].day, 25);
    // 1 January is in December's grid as a plain neighbour.
    compare(CalendarDate.gridDays(2026, 11, 1, "2027-01-01").filter(cell => cell.today).length, 0);
  }

  function test_week_numbers_data() {
    return [
          {
            tag: "Monday, week 53",
            year: 2026,
            month: 11,
            first: 1,
            weeks: [49, 50, 51, 52, 53]
          },
          {
            tag: "Sunday, new year",
            year: 2027,
            month: 0,
            first: 0,
            weeks: [53, 1, 2, 3, 4, 5]
          },
          {
            tag: "across a clock change",
            year: 2026,
            month: 2,
            first: 1,
            weeks: [9, 10, 11, 12, 13, 14]
          }
        ];
  }

  function test_week_numbers(data) {
    compare(CalendarDate.weekNumbers(CalendarDate.gridDays(data.year, data.month, data.first, ""), data.first), data.weeks);
  }

  function test_day_length_data() {
    return [
          {
            tag: "ordinary",
            date: day(2026, 5, 10),
            hours: 24
          },
          {
            tag: "spring",
            date: day(2026, 2, 8),
            hours: losAngeles ? 23 : 24
          },
          {
            tag: "autumn",
            date: day(2026, 10, 1),
            hours: losAngeles ? 25 : 24
          }
        ];
  }

  // Events at both ends of a day are in that day only, whatever its length.
  function test_day_length(data) {
    const range = CalendarDate.dayRange(data.date);
    compare((range.end - range.start) / 3600, data.hours);
    const next = day(data.date.year, data.date.month, data.date.day + 1);
    const first = event(range.start, range.start + 1800), last = event(range.end - 1800, range.end);
    const after = event(range.end, range.end + 1800), point = event(range.end, range.end);
    compare(CalendarDate.eventsForDay([first, last, after, point], data.date), [first, last]);
    compare(CalendarDate.eventsForDay([first, last, after, point], next), [after, point]);

    const whole = event(range.start, range.end, true);
    verify(!CalendarDate.isMultiDay(whole));
    compare(CalendarDate.eventsForDay([whole], next), []);
  }

  // The provider says so. The same times without it are a timed event.
  function test_all_day_is_what_the_calendar_says() {
    const start = seconds(2026, 5, 10), end = seconds(2026, 5, 11);
    verify(CalendarDate.isAllDay(event(start, end, true)));
    verify(!CalendarDate.isAllDay(event(start, end)));
    verify(!CalendarDate.isAllDay({
                                    start: start,
                                    end: end
                                  }));
    verify(CalendarDate.isAllDay(event(start, seconds(2026, 5, 13), true)));
  }

  // Rows saved before the field existed can't be told apart from timed ones.
  function test_rows_that_say_whether_they_last_whole_days() {
    const start = seconds(2026, 5, 10), end = seconds(2026, 5, 11);
    const old = {
      start: start,
      end: end
    };
    verify(CalendarDate.areComplete([]));
    verify(CalendarDate.areComplete([event(start, end, true), event(start, end)]));
    for (const row of [old, null, Object.assign({}, old, {
                                                  allDay: "true"
                                                })])
      verify(!CalendarDate.areComplete([event(start, end, true), row]));
  }

  // The end of an all-day event is the midnight after its last day.
  function test_all_day_over_several_days() {
    const days = event(seconds(2026, 5, 10), seconds(2026, 5, 13), true);
    verify(CalendarDate.isMultiDay(days));
    compare([9, 10, 11, 12, 13].map(date => CalendarDate.eventsForDay([days], day(2026, 5, date)).length), [0, 1, 1, 1, 0]);
    verify(!CalendarDate.isMultiDay(event(seconds(2026, 5, 10), seconds(2026, 5, 10), true)));
  }

  function test_malformed_events_are_in_no_day() {
    const start = seconds(2026, 5, 10, 9);
    compare(CalendarDate.eventsForDay([null, event(NaN, start), event(start, start - 1), event(start)], day(2026, 5, 10)), []);
  }

  function test_multi_day() {
    const trip = event(seconds(2026, 5, 10, 9), seconds(2026, 5, 12, 9));
    verify(CalendarDate.isMultiDay(trip));
    compare(CalendarDate.eventsForDay([trip], day(2026, 5, 11)), [trip]);
    verify(!CalendarDate.isMultiDay(event(seconds(2026, 5, 10, 9), seconds(2026, 5, 10, 10))));
  }

  function test_launch_date() {
    const january = CalendarDate.gridDays(2027, 0, 1, "");
    compare(CalendarDate.launchDate(january[0]), "12/28/26");
    compare(CalendarDate.launchDate(january[4]), "01/01/27");
  }

  // The public month receipt uses the same dates and the same membership.
  function test_public_month() {
    const month = Month.range({
                                year: 2026,
                                month: 3
                              });
    compare(month.start / 1000, CalendarDate.dayRange(day(2026, 2, 1)).start);
    compare(month.end / 1000, CalendarDate.dayRange(day(2026, 3, 1)).start);
    const start = month.start / 1000, end = month.end / 1000;
    const events = [event(start - 60, start), event(start - 60, start + 60), event(start, start), event(end - 60, end + 60), event(end, end)];
    compare(Month.receipt(month, "ready", events).appointments.map(row => row.start), [start - 60, start, end - 60]);
    const next = CalendarDate.dayRange(day(2026, 2, 1)).end;
    const kinds = [event(start, next, true), event(start, next),
                   {
                     start: start,
                     end: next
                   }
          ];
    compare(Month.receipt(month, "ready", kinds).appointments.map(row => row.allDay), [true, false, false]);
  }
}
