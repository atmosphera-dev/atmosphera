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
// near the poles, changes nothing.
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
