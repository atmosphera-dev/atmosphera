.pragma library

// Both instants are wall-clock milliseconds. An instant equal to the mark was
// already on screen when the history was opened.
function isUnread(timestamp, seen) {
    const instant = timestamp instanceof Date ? timestamp.getTime() : timestamp;
    const mark = Number.isFinite(seen) ? seen : 0;
    return Number.isFinite(instant) && instant > mark;
}

// What the sender decides about a history row. A replacement keeps the row's
// ID, so only these fields tell a newer notification from the one acted on.
function sameContent(left, right) {
    return ["summary", "body", "appName", "urgency", "iconName", "originalImage", "actionsJson"].every(field => left[field] === right[field]);
}
