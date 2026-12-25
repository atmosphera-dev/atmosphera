.pragma library

// A run of hot readings that deserves a warning and hasn't had one.
function isDue(entry, options) {
    return !entry.active && entry.strikes >= options.sustained && options.now >= entry.mutedUntil && options.now - entry.lastWarnedAt >= options.rateLimit;
}

// Decides which sensors to warn about after one poll. State is kept per sensor:
// {strikes, active, pending, mutedUntil, lastWarnedAt}. Options: offset, sustained,
// hysteresis, rateLimit, now and unseen, which says that nobody would see a warning.
// Then a warning stays pending while the sensor stays hot, and comes with the first
// poll that can be seen. Returns {state, warnings, withheld}; `withheld` has each
// warning that became pending in this poll.
function evaluate(state, readings, options) {
    const next = {};
    const warnings = [];
    const withheld = [];
    for (const reading of readings) {
        if (reading.crit <= 0)
            continue;
        const entry = Object.assign({strikes: 0, active: false, pending: false, mutedUntil: 0, lastWarnedAt: 0}, state[reading.id]);
        next[reading.id] = entry;
        const threshold = reading.crit - options.offset;
        if (!reading.valid || reading.temp <= 0) {
            // Unknown is neither hot nor cool: it only ends the run.
            entry.strikes = 0;
            entry.pending = false;
        } else if (reading.temp >= threshold) {
            entry.strikes++;
            if (isDue(entry, options)) {
                if (options.unseen) {
                    if (!entry.pending)
                        withheld.push({sensor: reading, threshold: threshold});
                    entry.pending = true;
                } else {
                    entry.active = true;
                    entry.pending = false;
                    entry.lastWarnedAt = options.now;
                    warnings.push({sensor: reading, threshold: threshold});
                }
            }
        } else {
            entry.strikes = 0;
            entry.pending = false;
            // Inside the hysteresis band the warning stays active.
            if (reading.temp < threshold - options.hysteresis)
                entry.active = false;
        }
    }
    return {state: next, warnings: warnings, withheld: withheld};
}

// Warnings start a new run of hot readings after this.
function interrupted(state) {
    const next = {};
    for (const id in state)
        next[id] = Object.assign({}, state[id], {strikes: 0, pending: false});
    return next;
}
