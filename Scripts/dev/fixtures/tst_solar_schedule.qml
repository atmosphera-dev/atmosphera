import QtQuick
import QtTest
import "../../../Helpers/SolarSchedule.js" as Schedule

// Runs in several time zones: results for a forecast must not depend on them.
TestCase {
  name: "SolarSchedule"

  readonly property int hour: 60 * 60 * 1000

  function forecast(offset) {
    return {
      utc_offset_seconds: offset,
      daily: {
        time: ["2026-03-07", "2026-03-08"],
        sunrise: ["2026-03-07T06:30", "2026-03-08T06:29"],
        sunset: ["2026-03-07T18:00", "2026-03-08T18:01"]
      }
    };
  }

  function modeAt(changes, now) {
    const current = Schedule.at(changes, now).current;
    return current ? current.darkMode : null;
  }

  function test_place_time_uses_the_offset_of_the_place() {
    compare(Schedule.placeTime("2026-06-21T05:30", 0), Date.UTC(2026, 5, 21, 5, 30));
    compare(Schedule.placeTime("2026-06-21T05:30", 19800), Date.UTC(2026, 5, 21, 0, 0));
    compare(Schedule.placeTime("2026-06-21T20:00:15", -14400), Date.UTC(2026, 5, 22, 0, 0, 15));
  }

  function test_place_time_refuses_what_is_no_time() {
    for (const text of [null, undefined, "", "2026-06-21", "2026-02-30T05:30", "2026-06-21T24:10", "2026-06-21T05:60", "2026-06-21T05:30:75", "2026-06-21T05:30Z"])
      verify(isNaN(Schedule.placeTime(text, 0)), String(text));
    for (const offset of [null, undefined, NaN, 1.5, "3600"])
      verify(isNaN(Schedule.placeTime("2026-06-21T05:30", offset)), String(offset));
  }

  function test_forecast_day() {
    // New York, on the night its clocks change. The offset of the answer holds for
    // all of it.
    const midnight = Date.UTC(2026, 2, 7, 5), changes = Schedule.forecastChanges(forecast(-18000), midnight);
    compare(modeAt(changes, midnight - 1), null, "before the forecast");
    compare(modeAt(changes, midnight), true, "before dawn");
    compare(modeAt(changes, midnight + 6.5 * hour - 1), true);
    compare(modeAt(changes, midnight + 6.5 * hour), false, "at sunrise");
    compare(modeAt(changes, midnight + 18 * hour), true, "at sunset");
    compare(modeAt(changes, midnight + 36 * hour), false, "the second day");
    compare(Schedule.at(changes, midnight + 12 * hour).next, {
              time: midnight + 18 * hour,
              darkMode: true
            });
  }

  function test_forecast_that_is_over_says_nothing() {
    const end = Date.UTC(2026, 2, 9, 5);
    compare(modeAt(Schedule.forecastChanges(forecast(-18000), end - 1), end - 1), true);
    compare(Schedule.forecastChanges(forecast(-18000), end), []);
  }

  function test_days_without_sunrise_or_sunset_change_nothing() {
    const now = Date.UTC(2026, 2, 7, 12), weather = forecast(0);
    weather.daily.sunrise = [null, "2026-03-08T00:00"];
    weather.daily.sunset = [null, "2026-03-08T00:00"];
    compare(Schedule.forecastChanges(weather, now), []);
    delete weather.daily.sunrise;
    compare(Schedule.forecastChanges(weather, now), []);
    delete weather.utc_offset_seconds;
    compare(Schedule.forecastChanges(weather, now), []);
    compare(Schedule.forecastChanges(null, now), []);
  }

  // Times of the U.S. Naval Observatory, in UTC and to the minute
  function test_calculated_sunrise_and_sunset_data() {
    return [
          {
            tag: "London, summer",
            place: [51.51, -0.13],
            sunrise: Date.UTC(2026, 5, 21, 3, 43),
            sunset: Date.UTC(2026, 5, 21, 20, 22)
          },
          {
            tag: "London, winter",
            place: [51.51, -0.13],
            sunrise: Date.UTC(2026, 11, 21, 8, 4),
            sunset: Date.UTC(2026, 11, 21, 15, 53)
          },
          {
            tag: "New York, sunset on the next day in UTC",
            place: [40.71, -74.01],
            sunrise: Date.UTC(2026, 5, 21, 9, 25),
            sunset: Date.UTC(2026, 5, 22, 0, 31)
          },
          {
            tag: "Sydney, winter, sunrise on the day before in UTC",
            place: [-33.87, 151.21],
            sunrise: Date.UTC(2026, 5, 20, 21, 0),
            sunset: Date.UTC(2026, 5, 21, 6, 54)
          },
          {
            tag: "Sydney, summer",
            place: [-33.87, 151.21],
            sunrise: Date.UTC(2026, 11, 20, 18, 41),
            sunset: Date.UTC(2026, 11, 21, 9, 5)
          },
          {
            tag: "Kiritimati, whose clock is a day ahead of its sun",
            place: [1.87, -157.4],
            sunrise: Date.UTC(2026, 2, 20, 16, 34),
            sunset: Date.UTC(2026, 2, 21, 4, 40)
          },
          {
            tag: "Tromso, winter",
            place: [69.65, 18.96],
            sunrise: Date.UTC(2026, 2, 1, 6, 10),
            sunset: Date.UTC(2026, 2, 1, 15, 45)
          },
          {
            tag: "Tromso, the last short night before the polar day",
            place: [69.65, 18.96],
            sunrise: Date.UTC(2026, 4, 16, 23, 18),
            sunset: Date.UTC(2026, 4, 17, 22, 28)
          }
        ];
  }

  function test_calculated_sunrise_and_sunset(row) {
    const middle = (row.sunrise + row.sunset) / 2, minute = 60 * 1000;
    for (const now of [middle, row.sunrise + 10 * minute, row.sunset - 10 * minute]) {
      const found = Schedule.at(Schedule.solarChanges(String(row.place[0]), String(row.place[1]), now), now);
      compare(found.current.darkMode, false);
      compare(found.next.darkMode, true);
      const tolerance = 2 * minute;
      verify(Math.abs(found.current.time - row.sunrise) <= tolerance, `sunrise ${new Date(found.current.time).toISOString()}`);
      verify(Math.abs(found.next.time - row.sunset) <= tolerance, `sunset ${new Date(found.next.time).toISOString()}`);
    }
    compare(modeAt(Schedule.solarChanges(row.place[0], row.place[1], row.sunrise - 10 * minute), row.sunrise - 10 * minute), true, "before sunrise");
    compare(modeAt(Schedule.solarChanges(row.place[0], row.place[1], row.sunset + 10 * minute), row.sunset + 10 * minute), true, "after sunset");
  }

  // Also times of the Observatory: the only one of that day, and the next change
  function test_days_with_only_one_of_them_data() {
    return [
          {
            tag: "only a sunset, at the end of the polar day",
            place: [66, 0],
            only: Date.UTC(2026, 5, 30, 23, 47),
            next: Date.UTC(2026, 6, 1, 0, 20),
            darkMode: true
          },
          {
            tag: "only a sunrise, at the start of the polar day",
            place: [67.5, 0],
            only: Date.UTC(2026, 4, 29, 0, 18),
            next: null,
            darkMode: false
          }
        ];
  }

  function test_days_with_only_one_of_them(row) {
    const minute = 60 * 1000, noon = Math.floor(row.only / (24 * hour)) * 24 * hour + 12 * hour;
    const day = Schedule.solarChanges(row.place[0], row.place[1], noon).filter(change => Math.abs(change.time - noon) < 12 * hour);
    compare(day.length, 1);
    compare(day[0].darkMode, row.darkMode);
    verify(Math.abs(day[0].time - row.only) <= 2 * minute, new Date(day[0].time).toISOString());
    for (const [now, darkMode] of [[row.only - 5 * minute, !row.darkMode], [noon, false], [row.only + 5 * minute, row.darkMode]])
      compare(modeAt(Schedule.solarChanges(row.place[0], row.place[1], now), now), darkMode, new Date(now).toISOString());
    if (row.next) {
      const now = row.only + 5 * minute, next = Schedule.at(Schedule.solarChanges(row.place[0], row.place[1], now), now).next;
      compare(next.darkMode, !row.darkMode);
      verify(Math.abs(next.time - row.next) <= 2 * minute, new Date(next.time).toISOString());
    }
  }

  function test_polar_day_and_night() {
    const june = Date.UTC(2026, 5, 21), december = Date.UTC(2026, 11, 21);
    for (const place of [[69.65, 18.96], [90, 0], [-77.85, 166.67], [-90, 0]]) {
      const north = place[0] > 0;
      for (let clock = 0; clock < 24; clock++) {
        for (const midnight of [june, december]) {
          const now = midnight + clock * hour, found = Schedule.at(Schedule.solarChanges(place[0], place[1], now), now);
          compare(found.current.darkMode, north !== (midnight === june), `${place} ${new Date(now).toISOString()}`);
          verify(found.next !== null, "it is looked at again");
        }
      }
    }
  }

  function test_no_place_no_times() {
    for (const bad of ["", "north", null, undefined, NaN]) {
      compare(Schedule.solarChanges(bad, "10", 0), [], String(bad));
      compare(Schedule.solarChanges("10", bad, 0), [], String(bad));
    }
    compare(Schedule.solarChanges("91", "10", 0), []);
  }

  function test_the_place_fills_what_the_forecast_leaves_open() {
    const weather = forecast(-18000), noon = Date.UTC(2026, 2, 7, 17), later = Date.UTC(2026, 2, 12, 17);
    compare(Schedule.at(Schedule.placeChanges(weather, "40.71", "-74.01", noon), noon), {
              current: {
                time: Date.UTC(2026, 2, 7, 11, 30),
                darkMode: false
              },
              next: {
                time: Date.UTC(2026, 2, 7, 23),
                darkMode: true
              }
            });
    // The evening of its last day: the next sunrise is not in it.
    const evening = Date.UTC(2026, 2, 9, 1), next = Schedule.at(Schedule.placeChanges(weather, "40.71", "-74.01", evening), evening).next;
    compare(next.darkMode, false);
    verify(next.time > evening);
    for (const none of [null,
                        {},
                        weather])
      compare(Schedule.placeChanges(none, "40.71", "-74.01", later), Schedule.solarChanges("40.71", "-74.01", later));
    compare(Schedule.placeChanges(null, "", "", later), []);
  }

  function manual(sunrise, sunset, clock) {
    const now = new Date(2026, 5, 10, clock).getTime();
    return modeAt(Schedule.manualChanges(sunrise, sunset, now), now);
  }

  function test_manual_day() {
    compare(manual("06:00", "18:00", 5), true);
    compare(manual("06:00", "18:00", 6), false);
    compare(manual("06:00", "18:00", 18), true);
    const now = new Date(2026, 5, 10, 20).getTime();
    compare(Schedule.at(Schedule.manualChanges("06:00", "18:00", now), now).next, {
              time: new Date(2026, 5, 11, 6).getTime(),
              darkMode: false
            });
  }

  function test_manual_sunset_after_midnight() {
    compare(manual("07:00", "01:00", 0), false, "still the day before");
    compare(manual("07:00", "01:00", 3), true);
    compare(manual("07:00", "01:00", 12), false);
    const now = new Date(2026, 5, 10, 12).getTime();
    compare(Schedule.at(Schedule.manualChanges("07:00", "01:00", now), now).next.time, new Date(2026, 5, 11, 1).getTime());
  }

  function test_manual_edges() {
    compare(manual("06:00", "06:00", 12), true, "a day without length is dark, as before");
    for (const text of ["", "25:00", "06:75", "soon", null])
      compare(Schedule.manualChanges(text, "18:00", 0), [], String(text));
  }

  function test_delay_fits_a_timer() {
    compare(Schedule.delayUntil(1500, 1000), 500);
    compare(Schedule.delayUntil(1000, 1000), 1);
    compare(Schedule.delayUntil(1e13, 0), 2147483647);
  }
}
