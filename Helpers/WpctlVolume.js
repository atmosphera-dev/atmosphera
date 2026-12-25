.pragma library

// A change is {volume}, {muted} or both. The later one wins, field by field, and
// a new volume also unmutes.
function mergeChange(earlier, later) {
    const implied = later.volume !== undefined && later.muted === undefined ? {"muted": false} : {};
    return Object.assign({}, earlier, later, implied);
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
