.pragma library

// Rules for changing a device with wpctl. Mute and volume are written apart, so
// each has a queue of its own. Work is {node, id, value}: one absolute value and
// the device it was made for; node and id are null while PipeWire names no default.
// `works` is the running work, if any, and then the waiting ones, oldest first.

// A new queue in which this work replaces what waits for the same device. A mute
// goes to the front, so that even older mutes don't hold it up.
function enqueue(queue, work) {
    if (work.value === true)
        return [work].concat(queue.filter(waiting => waiting.node !== work.node));
    if (valueFor(queue, work.node) === undefined)
        return queue.concat([work]);
    return queue.map(waiting => waiting.node === work.node ? work : waiting);
}

// The work to send next: the newest mute, else what waits longest.
function nextWork(queue) {
    return queue.find(work => work.value === true) ?? queue[0] ?? null;
}

// The newest value on its way to a device, or undefined.
function valueFor(works, node) {
    return works.filter(work => work.node === node).pop()?.value;
}

// A volume asked for alone also unmutes, but never against a mute that has not
// arrived yet. A mute made without a known device may be for this one.
function accept(change, muteWorks, node) {
    const muting = muteWorks.some(work => work.value === true && (work.node === node || work.node === null));
    const unmutes = change.volume !== undefined && change.muted === undefined && !muting;
    return Object.assign({}, change, unmutes ? {"muted": false} : {});
}

// What the end of a command says about its value: "confirmed", "failed", or
// "unknown" for one that was stopped at any point, maybe after it took effect.
function outcome(result) {
    if (result.exitStatus === 0)
        return result.exitCode === 0 ? "confirmed" : "failed";
    return result.exitStatus === null ? "failed" : "unknown";
}

// How to go on after a command: write the value through PipeWire, send it again.
// An unmute that may have arrived is never written twice: it could undo a mute
// made elsewhere since. A mute is sent until it is known to have arrived.
function recovery(value, outcome) {
    const unknown = outcome === "unknown";
    return {
        "throughPipeWire": outcome === "failed" || (unknown && value !== false),
        "again": unknown && value === true
    };
}

// The last known level under the values still on their way, or null without any.
function shownLevel(read, fallback, pending) {
    const fields = Object.keys(pending).filter(field => pending[field] !== undefined);
    if (fields.length === 0)
        return read;
    const level = Object.assign({}, read ?? fallback);
    for (const field of fields)
        level[field] = pending[field];
    return level;
}

function command(target, field, value) {
    if (field === "muted")
        return ["wpctl", "set-mute", target, value ? "1" : "0"];
    return ["wpctl", "set-volume", target, Math.round(value * 10000) / 100 + "%"];
}

// "Volume: 0.40 [MUTED]" as printed by wpctl get-volume, or null.
function parseLevel(text) {
    const match = String(text || "").match(/Volume:\s*([0-9]*\.?[0-9]+)/i);
    if (!match)
        return null;
    return {"volume": Number(match[1]), "muted": /\[MUTED\]/i.test(text)};
}
