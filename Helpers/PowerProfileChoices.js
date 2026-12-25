.pragma library

// The profiles the shell knows, slowest first. value matches Quickshell's
// PowerProfile enum, wire the D-Bus name, key the settings and IPC spelling.
var KNOWN = [
    {value: 0, wire: "power-saver", key: "powersaver"},
    {value: 1, wire: "balanced", key: "balanced"},
    {value: 2, wire: "performance", key: "performance"}
];
var UNKNOWN = -1;

function find(field, content) {
    return KNOWN.find(profile => profile[field] === content);
}

function fromWire(name) {
    var profile = find("wire", name);
    return profile ? profile.value : UNKNOWN;
}

function fromKey(key) {
    var profile = find("key", key);
    return profile ? profile.value : UNKNOWN;
}

function toWire(value) {
    var profile = find("value", value);
    return profile ? profile.wire : "";
}

function toKey(value) {
    var profile = find("value", value);
    return profile ? profile.key : "";
}

// Known profiles a daemon offers, in the order above, each once.
function supported(inventory) {
    var offered = Array.from(inventory || []).map(entry => fromWire(entry && entry.Profile));
    return KNOWN.map(profile => profile.value).filter(value => offered.indexOf(value) !== -1);
}

// The neighbour of current in a cycle, or UNKNOWN when there is nowhere to go.
function step(choices, current, offset) {
    var index = choices.indexOf(current);
    if (index === -1 || choices.length < 2)
        return UNKNOWN;
    return choices[(index + offset + choices.length) % choices.length];
}
