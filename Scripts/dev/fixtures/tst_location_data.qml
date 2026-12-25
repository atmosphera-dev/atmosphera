import QtQuick
import QtTest
import "../../../Helpers/LocationData.js" as Data

TestCase {
  name: "LocationData"

  function reply() {
    return {
      latitude: 52.52,
      longitude: 13.42,
      current_weather: {
        temperature: 0,
        windspeed: 3.5,
        weathercode: 0,
        is_day: 1
      },
      daily: {
        time: ["2026-12-25", "2026-12-26"],
        weathercode: [3, 61],
        temperature_2m_max: [2, -1],
        temperature_2m_min: [-4, null]
      }
    };
  }

  function test_coordinates() {
    compare(Data.coordinates("52.5", 13.4), {
              latitude: "52.5",
              longitude: "13.4"
            });
    compare(Data.coordinates(0, 0).latitude, "0");
    for (const bad of ["", " ", null, undefined, true, "north", NaN, Infinity, 90.1]) {
      compare(Data.coordinates(bad, 13), null, `latitude ${bad}`);
      if (bad !== 90.1)
        compare(Data.coordinates(52, bad), null, `longitude ${bad}`);
    }
    compare(Data.coordinates(52, -180.5), null);
  }

  function test_forecast_accepts_what_views_can_read() {
    verify(Data.forecast(reply()) !== null);
    compare(Data.forecast(null), null);
    compare(Data.forecast({}), null);
    const broken = {
      temperature: weather => weather.current_weather.temperature = "warm",
      windspeed: weather => delete weather.current_weather.windspeed,
      code: weather => weather.current_weather.weathercode = null,
      day: weather => weather.current_weather.is_day = "yes",
      dates: weather => weather.daily.time[1] = "tomorrow",
      shorter: weather => weather.daily.weathercode.pop(),
      missing: weather => delete weather.daily.temperature_2m_max,
      daily: weather => delete weather.daily
    };
    for (const name of Object.keys(broken)) {
      const weather = reply();
      broken[name](weather);
      compare(Data.forecast(weather), null, name);
    }
  }

  function test_cached_place() {
    const cache = {
      name: "Berlin",
      latitude: "52.5",
      longitude: "13.4",
      weather: reply(),
      weatherLastFetch: 500
    };
    compare(Data.cachedPlace(cache).fetchedAt, 500);
    compare(Data.cachedPlace(cache).name, "Berlin");
    // Coordinates are useful without a forecast, or with an unusable one.
    cache.weather = {};
    compare(Data.cachedPlace(cache).weather, null);
    compare(Data.cachedPlace(cache).fetchedAt, 0);
    compare(Data.cachedPlace(cache).latitude, "52.5");
    cache.latitude = "";
    compare(Data.cachedPlace(cache), null);
  }

  function test_geocoded_place_is_named_as_asked() {
    const place = Data.geocodedPlace("Berlin", [
                                       {
                                         lat: "52.5",
                                         lon: "13.4",
                                         name: "Somewhere"
                                       }
                                     ]);
    compare(place.name, "Berlin");
    compare(place.weather, null);
    compare(Data.geocodedPlace("Nowhere", []), null);
    compare(Data.geocodedPlace("Nowhere", {}), null);
  }

  function test_located_place_keeps_the_forecast_of_the_same_place() {
    const known = {
      name: "Berlin",
      weather: reply(),
      fetchedAt: 500
    };
    const answer = {
      status: "success",
      lat: 52.4,
      lon: 13.3,
      city: "Berlin",
      country: "Germany"
    };
    compare(Data.locatedPlace(known, answer).fetchedAt, 500);
    compare(Data.locatedPlace(known, answer).latitude, "52.4");
    compare(Data.locatedPlace(known, answer).label, "Berlin, Germany");
    answer.city = "Potsdam";
    compare(Data.locatedPlace(known, answer).weather, null);
    compare(Data.locatedPlace(null, answer).name, "Potsdam");
    answer.status = "fail";
    compare(Data.locatedPlace(known, answer), null);
  }

  function test_forecast_place() {
    const place = {
      name: "Berlin",
      label: "Berlin, Germany",
      latitude: "52.5",
      longitude: "13.4",
      weather: null,
      fetchedAt: 0
    };
    const found = Data.forecastPlace(place, reply(), 900);
    compare(found.name, "Berlin");
    compare(found.latitude, "52.52");
    compare(found.fetchedAt, 900);
    compare(place.weather, null, "the earlier place is not edited");
    compare(Data.forecastPlace(place, {
                                 latitude: 1,
                                 longitude: 1
                               }, 900), null);
  }

  function test_forecast_due() {
    const place = {
      weather: reply(),
      fetchedAt: 100
    };
    verify(!Data.forecastDue(place, 1899, 1800));
    verify(Data.forecastDue(place, 1900, 1800));
    place.weather = null;
    verify(Data.forecastDue(place, 100, 1800));
  }

  function test_forecast_rows() {
    compare(Data.forecastRows(null, 4), []);
    compare(Data.forecastRows(reply(), 4).length, 2);
    compare(Data.forecastRows(reply(), 1), [
              {
                day: "2026-12-25",
                code: 3,
                max: 2,
                min: -4
              }
            ]);
  }

  function test_shown_temperature() {
    for (const [celsius, fahrenheit] of [[20, 68], [0, 32], [-4, 25], [-18, 0], [-20, -4]]) {
      compare(String(Data.shownTemperature(celsius, false)), String(celsius));
      compare(String(Data.shownTemperature(celsius, true)), String(fahrenheit), `${celsius} in Fahrenheit`);
    }
    compare(String(Data.shownTemperature(-0.4, false)), "0");
    for (const unknown of [null, undefined, NaN, "3", true]) {
      compare(Data.shownTemperature(unknown, false), null);
      compare(Data.shownTemperature(unknown, true), null);
    }
  }

  function test_humidity_text() {
    compare(Data.humidityText(null), "");
    compare(Data.humidityText(reply()), "");
    compare(Data.humidityText({
                                current: {
                                  relativehumidity_2m: 0
                                }
                              }), "0% humidity");
  }
}
