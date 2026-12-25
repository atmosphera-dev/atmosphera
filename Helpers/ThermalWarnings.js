.pragma library

// A run of hot readings that deserves a warning and hasn't had one.
function isDue(entry, options) {
    return !entry.active && entry.strikes >= options.sustained && options.now >= entry.mutedUntil && options.now - entry.lastWarnedAt >= options.rateLimit;
}

// Whether a warning was given while nobody knew if the session was locked, and is
// still worth giving to someone who can be sure to see it.
function isOwed(entry, options) {
    return entry.active && entry.pending && entry.strikes >= options.sustained && options.now >= entry.mutedUntil;
}

// Decides which sensors to warn about after one poll. State is kept per sensor:
// {strikes, active, pending, mutedUntil, lastWarnedAt}. Options: offset, sustained,
// hysteresis, rateLimit, now and lock: "locked", "unlocked" or "unknown".
// Behind a lock a warning is only pending while the sensor stays hot, and is given
// after the lock. While the lock is unknown it is given once and stays pending:
// the first poll that finds the session unlocked settles it by giving it again.
// Returns {state, warnings, withheld}; `withheld` has each warning that a lock held
// back in this poll.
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
            entry.pending = entry.pending && entry.active;
        } else if (reading.temp >= threshold) {
            entry.strikes++;
            const due = isDue(entry, options);
            if (options.lock === "locked") {
                if (due && !entry.pending)
                    withheld.push({sensor: reading, threshold: threshold});
                entry.pending = entry.pending || due;
            } else if (due || (options.lock === "unlocked" && isOwed(entry, options))) {
                entry.active = true;
                entry.pending = options.lock !== "unlocked";
                entry.lastWarnedAt = options.now;
                warnings.push({sensor: reading, threshold: threshold});
            }
        } else {
            entry.strikes = 0;
            // Inside the hysteresis band the warning stays active, and owed if it was.
            if (reading.temp < threshold - options.hysteresis)
                entry.active = false;
            entry.pending = entry.pending && entry.active;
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

// Muting is an answer to the notice, so someone has seen it.
function muted(state, id, until) {
    return Object.assign({}, state, {[id]: Object.assign({}, state[id], {mutedUntil: until, pending: false})});
}
