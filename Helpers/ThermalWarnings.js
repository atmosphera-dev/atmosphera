.pragma library

// Decides which sensors to warn about after one poll. State is kept per sensor:
// {strikes, active, mutedUntil, lastWarnedAt}. Options: offset, sustained,
// hysteresis, rateLimit and now. Returns {state, warnings}.
function evaluate(state, readings, options) {
    const next = {};
    const warnings = [];
    for (const reading of readings) {
        if (reading.crit <= 0)
            continue;
        const entry = Object.assign({strikes: 0, active: false, mutedUntil: 0, lastWarnedAt: 0}, state[reading.id]);
        next[reading.id] = entry;
        const threshold = reading.crit - options.offset;
        if (!reading.valid || reading.temp <= 0) {
            // Unknown is neither hot nor cool: it only ends the run.
            entry.strikes = 0;
        } else if (reading.temp >= threshold) {
            entry.strikes++;
            if (!entry.active && entry.strikes >= options.sustained && options.now >= entry.mutedUntil && options.now - entry.lastWarnedAt >= options.rateLimit) {
                entry.active = true;
                entry.lastWarnedAt = options.now;
                warnings.push({sensor: reading, threshold: threshold});
            }
        } else {
            entry.strikes = 0;
            // Inside the hysteresis band the warning stays active.
            if (reading.temp < threshold - options.hysteresis)
                entry.active = false;
        }
    }
    return {state: next, warnings: warnings};
}

// Warnings start a new run of hot readings after this.
function interrupted(state) {
    const next = {};
    for (const id in state)
        next[id] = Object.assign({}, state[id], {strikes: 0});
    return next;
}
