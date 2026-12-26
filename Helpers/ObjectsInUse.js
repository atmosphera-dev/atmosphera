.pragma library

// Helper objects of windows, popups and pages, held while they are in use. Qt's
// garbage collector can miss an object that no script refers to, and clear its
// values and functions while it is still there. Its owner then calls functions
// that are gone. An object that a script property or list keeps doesn't need this.
var held = new Set();

// Call it from Component.onCompleted, and release() from Component.onDestruction.
// Not earlier: an object torn down before it completes never hears of its destruction.
function hold(object) {
    held.add(object);
}

function release(object) {
    held.delete(object);
}
