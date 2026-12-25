.pragma library

// When dark mode changes. A change is {time, darkMode}, with time in epoch
// milliseconds.

const DAY = 24 * 60 * 60 * 1000;

// Times from the forecast are written in the clock of the forecast's place, whose
// distance from UTC is `offsetSeconds`. The clock of this computer has no part in
// it. Returns epoch milliseconds, or NaN.
function placeTime(text, offsetSeconds) {
    const parts = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/.exec(text);
    if (!parts || !Number.isInteger(offsetSeconds))
        return NaN;
    const [year, month, day, hour, minute, second] = parts.slice(1).map(part => Number(part ?? 0));
    const time = Date.UTC(year, month - 1, day, hour, minute, second);
    // Date.UTC() turns February 30 into a day in March.
    if (new Date(time).toISOString().slice(0, 16) !== text.slice(0, 16))
        return NaN;
    return time - offsetSeconds * 1000;
}

// The forecast covers whole days. Before its first sunrise it is dark, and once
// its last day is over it says nothing. A day without a sunrise and a sunset, as
// near the poles, is left out.
function forecastChanges(weather, now) {
    const daily = weather?.daily, offset = weather?.utc_offset_seconds;
    const count = daily?.time?.length ?? 0;
    if (!(now < placeTime(`${daily?.time?.[count - 1]}T00:00`, offset) + DAY))
        return [];
    const changes = [];
    for (let i = 0; i < count; i++) {
        const sunrise = placeTime(daily.sunrise?.[i], offset), sunset = placeTime(daily.sunset?.[i], offset);
        if (!(sunrise < sunset))
            continue;
        if (i === 0)
            changes.push({time: placeTime(`${daily.time[0]}T00:00`, offset), darkMode: true});
        changes.push({time: sunrise, darkMode: false}, {time: sunset, darkMode: true});
    }
    return changes;
}

// Where the sun is at `time`: its declination in radians, and how far a sundial is
// ahead of the mean sun, in milliseconds. Meeus' low precision formulas, as used by
// NOAA, good to about a minute.
function sunAt(time) {
    const rad = Math.PI / 180;
    const t = (time / DAY + 2440587.5 - 2451545) / 36525;
    const longitude = (280.46646 + t * (36000.76983 + 0.0003032 * t)) * rad;
    const anomaly = (357.52911 + t * (35999.05029 - 0.0001537 * t)) * rad;
    const eccentricity = 0.016708634 - t * (0.000042037 + 0.0000001267 * t);
    const center = (1.914602 - t * (0.004817 + 0.000014 * t)) * Math.sin(anomaly) + (0.019993 - 0.000101 * t) * Math.sin(2 * anomaly) + 0.000289 * Math.sin(3 * anomaly);
    const node = (125.04 - 1934.136 * t) * rad;
    const apparent = longitude + (center - 0.00569 - 0.00478 * Math.sin(node)) * rad;
    const obliquity = (23.4392911 - 0.0130042 * t + 0.00256 * Math.cos(node)) * rad;
    const y = Math.pow(Math.tan(obliquity / 2), 2);
    const equation = y * Math.sin(2 * longitude) - 2 * eccentricity * Math.sin(anomaly) + 4 * eccentricity * y * Math.sin(anomaly) * Math.cos(2 * longitude) - y * y / 2 * Math.sin(4 * longitude) - 5 / 4 * eccentricity * eccentricity * Math.sin(2 * anomaly);
    return {declination: Math.asin(Math.sin(obliquity) * Math.sin(apparent)), ahead: equation / (2 * Math.PI) * DAY};
}

// The cosine of the sun's hour angle when its upper edge touches the horizon. Above 1
// the sun stays down that day, below -1 it stays up.
function horizonAngle(latitude, declination) {
    const phi = latitude * Math.PI / 180, altitude = -0.833 * Math.PI / 180;
    return (Math.sin(altitude) - Math.sin(phi) * Math.sin(declination)) / (Math.cos(phi) * Math.cos(declination));
}

// The sunrise (side -1) or sunset (side 1) of the day whose mean noon is `noon`, or
// NaN without one. The sun moves on during the day, so the time is refined.
function horizonTime(latitude, noon, side) {
    let time = noon;
    for (let i = 0; i < 4; i++) {
        const sun = sunAt(time);
        time = noon - sun.ahead + side * Math.acos(horizonAngle(latitude, sun.declination)) / (2 * Math.PI) * DAY;
    }
    return time;
}

// Yesterday to tomorrow at the place, calculated from its coordinates. Days are counted
// from one midnight of its mean sun to the next, and times are moments, so no clock or
// time zone has a part in it. A day on which the sun stays up is light, and one on which
// it stays down is dark.
function solarChanges(latitudeText, longitudeText, now) {
    const latitude = parseFloat(latitudeText), longitude = parseFloat(longitudeText);
    if (!(Math.abs(latitude) <= 90) || !(Math.abs(longitude) <= 180))
        return [];
    const east = longitude / 360 * DAY, today = Math.floor((now + east) / DAY) * DAY - east;
    const changes = [];
    for (const day of [-1, 0, 1]) {
        const midnight = today + day * DAY, noon = midnight + DAY / 2;
        const sunrise = horizonTime(latitude, noon, -1), sunset = horizonTime(latitude, noon, 1);
        // Where a polar day begins or ends, a day can have only one of them.
        if (!isNaN(sunrise))
            changes.push({time: sunrise, darkMode: false});
        if (!isNaN(sunset))
            changes.push({time: sunset, darkMode: true});
        if (isNaN(sunrise) && isNaN(sunset))
            changes.push({time: midnight, darkMode: horizonAngle(latitude, sunAt(noon).declination) > 0});
    }
    return changes;
}

// The forecast's own times where it has them, calculated ones before and after.
function placeChanges(weather, latitude, longitude, now) {
    const forecast = forecastChanges(weather, now), solar = solarChanges(latitude, longitude, now);
    if (forecast.length === 0)
        return solar;
    const first = forecast[0].time, last = forecast[forecast.length - 1].time;
    return [...solar.filter(change => change.time < first), ...forecast, ...solar.filter(change => change.time > last)];
}

function clockTime(text) {
    const parts = /^(\d{1,2}):(\d{2})$/.exec(text);
    return parts && Number(parts[1]) < 24 && Number(parts[2]) < 60 ? {hour: Number(parts[1]), minute: Number(parts[2])} : null;
}

// Yesterday to tomorrow in this computer's own time, whichever comes first in a day.
function manualChanges(sunriseText, sunsetText, now) {
    const sunrise = clockTime(sunriseText), sunset = clockTime(sunsetText);
    if (!sunrise || !sunset)
        return [];
    const today = new Date(now), changes = [];
    for (const day of [-1, 0, 1]) {
        for (const [clock, darkMode] of [[sunrise, false], [sunset, true]])
            changes.push({
                time: new Date(today.getFullYear(), today.getMonth(), today.getDate() + day, clock.hour, clock.minute).getTime(),
                darkMode: darkMode
            });
    }
    return changes;
}

// Returns the change in force and the one after it, either of which can be null.
function at(changes, now) {
    let current = null, next = null;
    for (const change of changes) {
        if (change.time <= now && (!current || change.time >= current.time))
            current = change;
        if (change.time > now && (!next || change.time < next.time))
            next = change;
    }
    return {current: current, next: next};
}

// A timer interval is a 32-bit number. Waking up early is harmless: the schedule
// is looked at again then.
function delayUntil(time, now) {
    return Math.min(Math.max(time - now, 1), 0x7fffffff);
}
