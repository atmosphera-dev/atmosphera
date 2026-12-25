.pragma library

// "all" switches every radio.
function covers(newer, older) {
    return newer.radio === "all" || newer.radio === older.radio;
}

// Put a request last in line, in place of the ones it covers. A narrower request
// waits behind a wider one, which still counts for the other radios. Callers whose
// request asked for the same are told when this one ends.
// A caller is {wanted, complete}: is it still waiting for this, and where to tell it.
function add(waiting, request) {
    let callers = [];
    const rest = [];
    for (const older of waiting) {
        if (!covers(request, older))
            rest.push(older);
        else if (older.blocked === request.blocked)
            callers = callers.concat(older.callers);
    }
    return rest.concat([Object.assign({}, request, {callers: callers.concat(request.callers)})]);
}

// What was asked last for exactly this radio or "all": block it, or not. Null if nothing was.
function asked(requests, radio) {
    const same = requests.filter(request => request.radio === radio);
    return same.length ? same[same.length - 1].blocked : null;
}

// The first request that someone still wants, and what waits after it.
function next(waiting) {
    const index = waiting.findIndex(request => request.callers.some(caller => caller.wanted()));
    return {
        request: index < 0 ? null : waiting[index],
        waiting: index < 0 ? [] : waiting.slice(index + 1)
    };
}
