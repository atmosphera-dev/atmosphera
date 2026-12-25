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
