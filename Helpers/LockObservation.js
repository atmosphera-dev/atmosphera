.pragma library

// What the shell can honestly say about the session lock. "locked" needs
// positive evidence: this shell's own confirmed lock, or a lock hint from a
// compositor known to publish one. Everything else is "unlocked" only when
// such a hint says so and no lock of ours is under way; otherwise "unknown".
function project(facts) {
    var hinted = facts.hintQualified && facts.hintAvailable;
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
        sessionEnded: facts.sessionEnded === true,
        hintAvailable: facts.hintAvailable,
        hintValue: facts.hintAvailable ? facts.hintValue : null
    };
}

// Only niri keeps LockedHint current, and only for its own login session.
function hintQualified(isNiriSession, observedSession, ownSession) {
    return isNiriSession && observedSession !== "" && observedSession === ownSession;
}

// What stays closed because of a lock. Losing the evidence of a lock is not its
// end, so the hold lasts until something that saw the lock reports an unlock or
// the session itself is over.
function noHold() {
    return {held: false, managed: false};
}

function holdAfter(previous, seen) {
    if (seen.active)
        return {held: true, managed: previous.managed || seen.managedConfirmed};
    var hintEnded = seen.hintQualified && seen.hintAvailable;
    var ownLockEnded = previous.managed && seen.managedState === "unlocked";
    // Outside niri a hint was never evidence, so there is nothing to wait for.
    var hintVoid = !seen.hintQualified && !previous.managed;
    return !previous.held || seen.sessionEnded || hintEnded || ownLockEnded || hintVoid ? noHold() : previous;
}
