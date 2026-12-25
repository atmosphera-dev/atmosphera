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
        session: facts.session || "",
        sessionEnded: facts.sessionEnded === true,
        hintAvailable: facts.hintAvailable,
        hintValue: facts.hintAvailable ? facts.hintValue : null
    };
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
    var hintUsable = seen.hintQualified && seen.hintAvailable;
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
