.pragma library

// A change is {volume}, {muted} or both. The later one wins, field by field, and
// a new volume also unmutes.
function mergeChange(earlier, later) {
    const implied = later.volume !== undefined && later.muted === undefined ? {"muted": false} : {};
    return Object.assign({}, earlier, later, implied);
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

// Everything still on its way to one device as a single change, or null.
function changeFor(works, node) {
    return works.filter(work => work.node === node).reduce((change, work) => mergeChange(change, work.change), null);
}

// One program per step, so that stopping a step stops wpctl itself.
function commands(target, change) {
    const steps = [];
    if (change.muted !== undefined)
        steps.push(["wpctl", "set-mute", target, change.muted ? "1" : "0"]);
    if (change.volume !== undefined)
        steps.push(["wpctl", "set-volume", target, Math.round(change.volume * 10000) / 100 + "%"]);
    return steps;
}

// "Volume: 0.40 [MUTED]" as printed by wpctl get-volume, or null.
function parseLevel(text) {
    const match = String(text || "").match(/Volume:\s*([0-9]*\.?[0-9]+)/i);
    if (!match)
        return null;
    return {"volume": Number(match[1]), "muted": /\[MUTED\]/i.test(text)};
}
