.pragma library

// Terminal states of one hook run. The child has always ended by then.
var SUCCEEDED = "succeeded";
var FAILED = "failed";
var FAILED_TO_START = "failed-to-start";
var TIMED_OUT = "timed-out";

function exited(timedOut, exitCode, exitStatus) {
    var state = timedOut ? TIMED_OUT : exitCode === 0 && exitStatus === 0 ? SUCCEEDED : FAILED;
    return {state: state, exitCode: exitCode, exitStatus: exitStatus};
}

function failedToStart() {
    return {state: FAILED_TO_START, exitCode: null, exitStatus: null};
}

// Whether the action behind a handler still runs once the handler has ended.
function shouldContinue(exclusive, outcome) {
    return !exclusive || outcome.state === SUCCEEDED || outcome.state === TIMED_OUT;
}
