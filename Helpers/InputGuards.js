.pragma library

// The input guards in use. Qt's garbage collector can miss an object that no script
// refers to, and clear its values and functions while it is still there.
var held = new Set();

// Only for a completed guard: one torn down before that never hears of its destruction.
function hold(guard) {
    held.add(guard);
}

function release(guard) {
    held.delete(guard);
}
