.pragma library

function dayKey(date) {
    return date.getFullYear() + "-" + (date.getMonth() + 1) + "-" + date.getDate();
}

// The calendar day before, whatever the length of the days between. Noon
// exists on every date, midnight does not where clocks change at midnight.
function previousDayKey(key) {
    const parts = key.split("-").map(Number);
    return dayKey(new Date(parts[0], parts[1] - 1, parts[2] - 1, 12));
}

function dayContext(todayKey) {
    return {today: todayKey, yesterday: previousDayKey(todayKey)};
}

// 0 = today, 1 = yesterday, 2 = any other day.
function rangeFor(timestamp, context) {
    const key = dayKey(new Date(timestamp));
    return key === context.today ? 0 : key === context.yesterday ? 1 : 2;
}
