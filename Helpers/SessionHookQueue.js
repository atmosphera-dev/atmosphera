.pragma library

// Power requests, numbered in the order the user asked. The rule:
// only the newest request's own continuation is ever carried out. An older one can
// lend it nothing but its session hook, running or finished, for the same action.
// Hooks run one at a time and nothing is carried out beside one, because a hook may
// still be saving something. An exclusive handler does the work itself: its request
// never arrives here, and older ones stay replaced.
//
// asked: the newest request. ready: that same request once its handler has ended,
// until it is carried out. hook: the session hook that runs, or that has finished
// and still counts for the newest request.
function idle() {
    return {asked: null, ready: null, hook: null};
}

function outcome(queue, dropped) {
    return {queue: queue, start: null, proceed: null, dropped: dropped};
}

// A finished hook counts only for a newest request that can still use it.
function usableHook(hook, asked) {
    return hook && hook.done && (asked.exclusive || asked.action !== hook.action) ? null : hook;
}

// To call when the user asks, before any handler starts.
function ask(queue, action, exclusive) {
    var asked = {serial: (queue.asked ? queue.asked.serial : 0) + 1, action: action, exclusive: exclusive === true};
    var next = outcome({asked: asked, ready: null, hook: usableHook(queue.hook, asked)}, queue.ready ? [queue.ready] : []);
    next.request = asked;
    return next;
}

// The handler of the request with this serial has ended.
function arrived(queue, request) {
    if (request.serial !== queue.asked.serial)
        return outcome(queue, [request]);
    return advance({asked: queue.asked, ready: request, hook: queue.hook});
}

// The session hook that was started has ended.
function settled(queue) {
    var hook = usableHook({action: queue.hook.action, done: true}, queue.asked);
    return advance({asked: queue.asked, ready: queue.ready, hook: hook});
}

// start: the request whose hook runs now. proceed: the one to carry out now.
function advance(queue) {
    if (!queue.ready || queue.hook && !queue.hook.done)
        return outcome(queue, []);
    var next;
    if (queue.hook) {
        next = outcome({asked: queue.asked, ready: null, hook: null}, []);
        next.proceed = queue.ready;
    } else {
        next = outcome({asked: queue.asked, ready: queue.ready, hook: {action: queue.ready.action, done: false}}, []);
        next.start = queue.ready;
    }
    return next;
}
