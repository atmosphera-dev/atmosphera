.pragma library

// What one attached logind session has said about its LockedHint. Snapshots
// are replaced, never edited; "unlocked" marks a real true-to-false step in
// the same session object, the only thing that may count as an unlock.
//
// logind does not save the hint: after a restart it says false, also behind a
// lock, until the compositor sets it again. "witnessed" tells whether this logind
// has known of a lock itself, by a true value or by announcing any change (it
// announces nothing else). Its false says nothing about earlier locks before that.
var SESSION_INTERFACE = "org.freedesktop.login1.Session";

function initial() {
    return {sequence: 0, available: false, locked: false, sampled: false, unlocked: false, witnessed: false, read: true};
}

function sample(previous, sequence, value, announced) {
    return {sequence: sequence, available: true, locked: value, sampled: true,
            unlocked: previous.sampled && previous.locked && !value,
            witnessed: previous.witnessed || value || announced, read: false};
}

// The value is unknown until a read succeeds. The last sample is kept only to
// recognise a later unlock.
function withdrawn(previous, sequence) {
    return {sequence: sequence, available: false, locked: previous.locked, sampled: previous.sampled, unlocked: false,
            witnessed: previous.witnessed, read: true};
}

// null when the signal says nothing about LockedHint.
function signalled(previous, iface, changed, invalidated) {
    if (iface !== SESSION_INTERFACE)
        return null;
    var reported = !!changed && Object.prototype.hasOwnProperty.call(changed, "LockedHint");
    var dropped = Array.from(invalidated || []).indexOf("LockedHint") !== -1;
    if (!reported && !dropped)
        return null;
    if (dropped || typeof changed.LockedHint !== "boolean")
        return withdrawn(previous, previous.sequence + 1);
    return sample(previous, previous.sequence + 1, changed.LockedHint, true);
}

// A read answers for the moment it was sent: a signal received since then is
// newer, so the reply is dropped. null means nothing changed.
function answered(previous, askedAt, ok, value) {
    if (askedAt !== previous.sequence)
        return null;
    return ok && typeof value === "boolean" ? sample(previous, askedAt, value, false) : withdrawn(previous, askedAt);
}
