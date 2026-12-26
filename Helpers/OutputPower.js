.pragma library

// What `timeout` exits with when the program does not exist.
const NOT_FOUND = 127;

function command(on) {
    return ["timeout", "5", "wlopm", on ? "--on" : "--off", "*"];
}

// The warning for a finished command, "" if it worked.
function failure(on, result) {
    if (result.success)
        return "";
    if (result.exitCode === NOT_FOUND)
        return "Screens can't be turned off or on: wlopm is not installed";
    return `Could not turn ${on ? "on" : "off"} the screens: ${(result.stderr || "").trim() || result.error}`;
}

// Runs one command at a time: an earlier "off" can't end after a later "on", and
// a compositor may refuse two programs that control the same screen.
// Of the requests made meanwhile only the last one counts. `run(on, done)` calls
// done(result) once; `warn(message)` hears about a missing program only once.
function create(run, warn) {
    let wanted = null;
    let busy = false;
    let missingReported = false;

    function finish(on, result) {
        busy = false;
        const message = failure(on, result);
        const missing = result.exitCode === NOT_FOUND;
        if (message && !(missing && missingReported))
            warn(message);
        missingReported = missingReported || missing;
        next();
    }

    function next() {
        if (busy || wanted === null)
            return;
        const on = wanted;
        wanted = null;
        busy = true;
        run(on, result => finish(on, result));
    }

    function request(on) {
        wanted = on;
        next();
    }

    return {request};
}
