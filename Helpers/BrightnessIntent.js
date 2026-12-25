.pragma library

// One monitor's requested brightness. `pending` is the newest request that has
// not been sent yet, `writing` the one a command is applying now. They are
// separate so that finishing or debouncing one can never drop the other.
function create() {
    return {pending: null, writing: null, serial: 0};
}

function clamp(value, minimum) {
    return Math.max(minimum, Math.min(1, value));
}

// A newer request replaces an unsent one, never the one being written.
function request(state, value, ready) {
    state.pending = {value: value, serial: ++state.serial, ready: ready};
    return state.pending;
}

function markReady(state) {
    if (state.pending)
        state.pending.ready = true;
}

// Relative steps build on the newest request, sent or not.
function latest(state, shown) {
    return state.pending ? state.pending.value : shown;
}

// One write at a time. Returns the request to send, or null.
function takeReadyWrite(state) {
    if (state.writing || !state.pending || !state.pending.ready)
        return null;
    state.writing = state.pending;
    state.pending = null;
    return state.writing;
}

// Returns false for a write that is not the current one.
function settleWrite(state, write) {
    if (!write || state.writing !== write)
        return false;
    state.writing = null;
    return true;
}

// Forget an unsent request, for example because it was meant for another device.
function discard(state) {
    state.pending = null;
    state.serial++;
}

// Forget an unsent request up to this serial. A newer one stays.
function discardThrough(state, serial) {
    if (state.pending && state.pending.serial <= serial)
        discard(state);
}

// A reading may only be shown if nothing was requested since it was taken.
function idle(state) {
    return !state.pending && !state.writing;
}
