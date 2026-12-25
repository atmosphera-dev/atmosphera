.pragma library

var FIRST = 250;

// How long to wait before the next try, and the wait after that one. limit
// bounds both, also when an earlier failure of another kind waited longer.
function retryWaits(delay, limit) {
    return {now: Math.min(delay, limit), next: Math.min(delay * 2, limit)};
}
