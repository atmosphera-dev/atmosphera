.pragma library

// Power requests with a session hook, one at a time. A hook may still be saving
// something, so a newer request waits for it instead of running beside it. Then
// only the newest request is carried out: the user's last choice. Asking again for
// the action whose hook is running is that choice already, so its hook runs once.
function idle() {
    return {running: null, waiting: null};
}

// start: the request whose hook runs now. dropped: a waiting one that was replaced.
function requested(queue, request) {
    if (queue.running) {
        var waiting = request.action === queue.running.action ? null : request;
        var repeated = !!queue.waiting && queue.waiting.action === request.action;
        return {queue: {running: queue.running, waiting: waiting}, start: null, dropped: repeated ? null : queue.waiting};
    }
    return {queue: {running: request, waiting: null}, start: request, dropped: null};
}

// The running hook has ended. Its action follows, unless a newer request waited.
function settled(queue) {
    if (queue.waiting)
        return {queue: {running: queue.waiting, waiting: null}, proceed: null, start: queue.waiting, dropped: queue.running};
    return {queue: idle(), proceed: queue.running, start: null, dropped: null};
}
