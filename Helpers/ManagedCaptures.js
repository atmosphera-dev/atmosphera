.pragma library

// Rules for the captures that Commons/Settings.qml keeps in the settings store until
// they are saved. A path is a list of names, and it covers everything below it.

function covers(path, other) {
    return path.every((name, index) => other[index] === name);
}

// Whether two lists of paths have a setting in common
function overlap(paths, others) {
    return paths.some(path => others.some(other => covers(path, other) || covers(other, path)));
}

// Whether a capture is not saved yet; "capturing" has no token so far
function unresolved(state) {
    return ["capturing", "retained", "saving", "stopped"].includes(state);
}

// Whether this operation of the store saves ordinary edits
function savesEdits(operation) {
    return ["autosave", "save", "saveSelected", "flush"].includes(operation);
}
