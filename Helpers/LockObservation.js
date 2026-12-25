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
        hintAvailable: facts.hintAvailable,
        hintValue: facts.hintAvailable ? facts.hintValue : null
    };
}

// Only niri keeps LockedHint current, and only for its own login session.
function hintQualified(isNiriSession, observedSession, ownSession) {
    return isNiriSession && observedSession !== "" && observedSession === ownSession;
}
