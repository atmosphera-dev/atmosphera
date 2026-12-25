.pragma library

// Checks on what the location services answer, and on what the cache holds.

function finite(value) {
    return typeof value === "number" && Number.isFinite(value);
}

function coordinate(value, limit) {
    if (typeof value !== "number" && (typeof value !== "string" || value.trim() === ""))
        return null;
    const degrees = Number(value);
    return Number.isFinite(degrees) && Math.abs(degrees) <= limit ? String(value) : null;
}

// Returns {latitude, longitude} as strings, or null.
function coordinates(latitude, longitude) {
    const position = {latitude: coordinate(latitude, 90), longitude: coordinate(longitude, 180)};
    return position.latitude !== null && position.longitude !== null ? position : null;
}

// Lists read back from the cache can be Qt sequences instead of arrays.
function entries(value) {
    return typeof value === "object" && Number.isInteger(value?.length) ? Array.from(value) : null;
}

// Returns a forecast every weather view can read, or null. Sunrise and sunset are
// left to the dark mode schedule: a place without them still has weather.
function forecast(reply) {
    const now = reply?.current_weather, daily = reply?.daily;
    if (!finite(now?.temperature) || !finite(now?.windspeed) || !finite(now?.weathercode) || ![0, 1, false, true].includes(now?.is_day))
        return null;
    const days = entries(daily?.time);
    if (!days || !days.every(day => typeof day === "string" && /^\d{4}-\d{2}-\d{2}$/.test(day)))
        return null;
    const columns = [daily.weathercode, daily.temperature_2m_max, daily.temperature_2m_min];
    return columns.every(column => entries(column)?.length === days.length) ? reply : null;
}

// A place is {name, label, latitude, longitude, weather, fetchedAt}. `name` is the
// configured name the coordinates were looked up for.
function cachedPlace(cache) {
    const position = coordinates(cache.latitude, cache.longitude);
    if (!position)
        return null;
    const weather = cache.weatherLastFetch > 0 ? forecast(cache.weather) : null;
    return Object.assign(position, {
        name: cache.name, label: cache.name, weather: weather, fetchedAt: weather ? cache.weatherLastFetch : 0
    });
}

// The geocoder's answer has no country to show.
function geocodedPlace(name, reply) {
    const position = coordinates(reply?.[0]?.lat, reply?.[0]?.lon);
    return position ? Object.assign(position, {name: name, label: `${name}, `, weather: null, fetchedAt: 0}) : null;
}

// Keeps the forecast when the address is still in the place already known.
function locatedPlace(known, reply) {
    const position = reply?.status !== "fail" ? coordinates(reply?.lat, reply?.lon) : null;
    if (!position)
        return null;
    const name = typeof reply.city === "string" ? reply.city : "";
    const same = known?.name === name;
    return Object.assign(position, {
        name: name, label: `${name}, ${reply.country}`, weather: same ? known.weather : null, fetchedAt: same ? known.fetchedAt : 0
    });
}

function forecastPlace(place, reply, now) {
    const position = coordinates(reply?.latitude, reply?.longitude);
    const weather = position ? forecast(reply) : null;
    return weather ? Object.assign({}, place, position, {weather: weather, fetchedAt: now}) : null;
}

function forecastDue(place, now, maximumAge) {
    return place.weather === null || now >= place.fetchedAt + maximumAge;
}

// The first `wanted` forecast days, fewer if the forecast is shorter. A view built
// from these rows never reads a forecast that has since been withdrawn.
function forecastRows(weather, wanted) {
    const daily = weather?.daily;
    return (entries(daily?.time) ?? []).slice(0, wanted).map((day, i) => ({
        day: day, code: daily.weathercode[i], max: daily.temperature_2m_max[i], min: daily.temperature_2m_min[i]
    }));
}

function fahrenheit(celsius) {
    return 32 + celsius * 1.8;
}

// A forecast temperature in the unit shown, or null when the forecast has none.
// Zero and below are temperatures like any other.
function shownTemperature(celsius, useFahrenheit) {
    return finite(celsius) ? Math.round(useFahrenheit ? fahrenheit(celsius) : celsius) : null;
}

function humidityText(weather) {
    const humidity = weather?.current?.relativehumidity_2m;
    return finite(humidity) ? humidity + "% humidity" : "";
}
