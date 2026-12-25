.pragma library

// Power requests, in the order the user asked, whatever their handlers and hooks
// take. Only the action asked for last is carried out, and once. Session hooks run
// one at a time: a hook may still be saving something, so nothing runs beside it.
// An exclusive handler does the work itself, so then no request is carried out.
function idle() {
    return {asked: null, carried: 0, running: null, waiting: null};
}

function changed(queue, changes) {
    return Object.assign({}, queue, changes);
}

// To call when the user asks, before any handler starts.
function ask(queue, action, exclusive) {
    var asked = {serial: (queue.asked ? queue.asked.serial : 0) + 1, action: action, exclusive: exclusive === true};
    return {queue: changed(queue, {asked: asked}), request: asked};
}

// Whether this action is still the last one asked for and not carried out yet.
function wanted(queue, request) {
    var asked = queue.asked;
    return !!asked && !asked.exclusive && asked.action === request.action && asked.serial > queue.carried;
}

function carriedOut(queue) {
    return changed(queue, {carried: queue.asked.serial});
}

// The request's handler has ended. start: the request whose hook runs now.
function arrived(queue, request) {
    if (!wanted(queue, request))
        return {queue: queue, start: null, proceed: null, dropped: [request]};
    if (!queue.running)
        return {queue: changed(queue, {running: request}), start: request, proceed: null, dropped: []};
    // Its hook is running already, so the request joins that run.
    var joins = queue.running.action === request.action;
    var replaced = queue.waiting && queue.waiting.action !== request.action ? [queue.waiting] : [];
    return {queue: changed(queue, {waiting: joins ? null : request}), start: null, proceed: null, dropped: replaced};
}

// The running hook has ended. proceed: the request whose action follows now. Neither
// is set while the last request's own handler is still running.
function settled(queue) {
    var running = queue.running, waiting = queue.waiting;
    var free = changed(queue, {running: null, waiting: null});
    if (wanted(queue, running))
        return {queue: carriedOut(free), start: null, proceed: running, dropped: waiting ? [waiting] : []};
    if (waiting && wanted(queue, waiting))
        return {queue: changed(free, {running: waiting}), start: waiting, proceed: null, dropped: [running]};
    return {queue: free, start: null, proceed: null, dropped: waiting ? [running, waiting] : [running]};
}
