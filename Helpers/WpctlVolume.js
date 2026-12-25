.pragma library

// A change is {volume}, {muted} or both. Asked for alone, a new volume also unmutes.
function accept(change) {
    const implied = change.volume !== undefined && change.muted === undefined ? {"muted": false} : {};
    return Object.assign({}, change, implied);
}

// The later change wins, field by field.
function mergeChange(earlier, later) {
    return Object.assign({}, earlier, later);
}

function without(change, field) {
    const rest = Object.assign({}, change);
    delete rest[field];
    return rest;
}

// Work is {node, id, change}: a change and the device it was made for. A queue has
// at most one piece of work per device, oldest first, and is never altered in place.
function enqueue(queue, work) {
    if (!queue.some(waiting => waiting.node === work.node))
        return queue.concat([work]);
    return queue.map(waiting => waiting.node !== work.node ? waiting
                     : Object.assign({}, work, {"change": mergeChange(waiting.change, work.change)}));
}

// Failed work joins what already waits for its device, which is newer and wins.
// Null when nothing waits for that device.
function requeue(queue, failed) {
    if (!queue.some(waiting => waiting.node === failed.node))
        return null;
    return queue.map(waiting => waiting.node !== failed.node ? waiting
                     : Object.assign({}, waiting, {"change": mergeChange(failed.change, waiting.change)}));
}

// Unfinished work that makes room for other work: still the next one for its device.
function putBack(queue, work) {
    return requeue(queue, work) ?? [work].concat(queue);
}

function mutes(work) {
    return work.change.muted === true;
}

// The work to send next: a mute goes before everything else.
function nextWork(queue) {
    return queue.find(mutes) ?? queue[0] ?? null;
}

// Everything still on its way to one device as a single change, or null.
function changeFor(works, node) {
    return works.filter(work => work.node === node).reduce((change, work) => mergeChange(change, work.change), null);
}

// The first field of a change to write, and its command; null when nothing is left.
// One program per step, so that stopping a step stops wpctl itself.
function nextStep(target, change) {
    if (change.muted !== undefined)
        return {"field": "muted", "command": ["wpctl", "set-mute", target, change.muted ? "1" : "0"]};
    if (change.volume !== undefined)
        return {"field": "volume", "command": ["wpctl", "set-volume", target, Math.round(change.volume * 10000) / 100 + "%"]};
    return null;
}

// "id 57, type PipeWire:Interface:Node" as printed first by wpctl inspect, or null.
function parseId(text) {
    const match = String(text || "").match(/^\s*id (\d+),/);
    return match ? Number(match[1]) : null;
}

// "Volume: 0.40 [MUTED]" as printed by wpctl get-volume, or null.
function parseLevel(text) {
    const match = String(text || "").match(/Volume:\s*([0-9]*\.?[0-9]+)/i);
    if (!match)
        return null;
    return {"volume": Number(match[1]), "muted": /\[MUTED\]/i.test(text)};
}
