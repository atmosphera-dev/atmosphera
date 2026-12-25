.pragma library

// What the shell can honestly say about the session lock. "locked" needs
// positive evidence: this shell's own confirmed lock, or a lock hint from a
// compositor known to publish one. Everything else is "unlocked" only when
// such a hint says so and no lock of ours is under way; otherwise "unknown".
function project(facts) {
    var hinted = hintCounts(facts);
    var hintLocked = hinted && facts.hintValue === true;
    var active = facts.managedConfirmed || hintLocked;
    var state = active ? "locked" : hinted && facts.managedState === "unlocked" ? "unlocked" : "unknown";
    return {
        active: active,
        state: state,
        source: facts.managedConfirmed ? (hintLocked ? "both" : "managed") : hintLocked ? "logind-hint" : "none",
        managedConfirmed: facts.managedConfirmed,
        managedState: facts.managedState,
        hintQualified: facts.hintQualified,
        session: facts.session || "",
        sessionEnded: facts.sessionEnded === true,
        hintAvailable: facts.hintAvailable,
        hintDoubted: facts.hintDoubted === true,
        hintValue: facts.hintAvailable ? facts.hintValue : null
    };
}

function hintCounts(facts) {
    return facts.hintQualified && facts.hintAvailable && facts.hintDoubted !== true;
}

// Only niri keeps LockedHint current. The observed session is the one the lock
// owner found behind this display; the shell's own environment may lack it.
function hintQualified(isNiriSession, observedSession) {
    return isNiriSession && observedSession !== "";
}

// What stays closed because of a lock. Losing the evidence of a lock is not its
// end, so the hold lasts until something that saw the lock reports an unlock or
// the session itself is over.
function noHold() {
    return {held: false, managed: false, hinted: false, session: ""};
}

function holdAfter(previous, seen) {
    var hintUsable = hintCounts(seen);
    if (seen.active)
        return {held: true, managed: previous.managed || seen.managedConfirmed, session: seen.session,
                hinted: previous.hinted && previous.session === seen.session || hintUsable && seen.hintValue === true};
    // Our own lock can be confirmed before its hint arrives: a false one from
    // before the lock says nothing about it.
    var hintEnded = hintUsable && previous.hinted;
    var ownLockEnded = previous.managed && seen.managedState === "unlocked";
    // A hint is evidence on niri and for its own session only.
    var hintVoid = !previous.managed && (!seen.hintQualified || seen.session !== previous.session);
    return !previous.held || seen.sessionEnded || hintEnded || ownLockEnded || hintVoid ? noHold() : previous;
}

function noFacts() {
    return {managedConfirmed: false, managedState: "", hintQualified: false, session: "", sessionEnded: false,
            hintAvailable: false, hintValue: false, hintWitnessed: false};
}

// A restarted logind says false because it doesn't know (LogindLockObservation.js).
// That cannot end a lock seen before it, and must not be called unlocked. So a
// false from a logind that has witnessed no lock is doubted for as long as a lock
// would be held without it. Without such a lock it counts.
function hintDoubted(previous, facts) {
    var unproven = facts.hintAvailable && facts.hintValue !== true && facts.hintWitnessed !== true;
    return unproven && holdAfter(previous, project(Object.assign({}, facts, {hintAvailable: false}))).held;
}

// The next snapshot and hold, from the previous hold and the facts of now.
function observe(previous, facts) {
    var snapshot = project(Object.assign({}, facts, {hintDoubted: hintDoubted(previous, facts)}));
    return {snapshot: snapshot, hold: holdAfter(previous, snapshot)};
}
