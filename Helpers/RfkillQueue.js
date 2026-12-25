.pragma library

// "all" switches every radio.
function covers(newer, older) {
    return newer.radio === "all" || newer.radio === older.radio;
}

// Put a request last in line, in place of the ones it covers. A narrower request
// waits behind a wider one, which still counts for the other radios. Callers whose
// request asked for the same are told when this one ends.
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
