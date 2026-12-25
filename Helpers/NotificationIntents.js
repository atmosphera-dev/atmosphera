.pragma library

// Both instants are wall-clock milliseconds. An instant equal to the mark was
// already on screen when the history was opened.
function isUnread(timestamp, seen) {
    const instant = timestamp instanceof Date ? timestamp.getTime() : timestamp;
    const mark = Number.isFinite(seen) ? seen : 0;
    return Number.isFinite(instant) && instant > mark;
}
