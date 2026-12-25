.pragma library

// Request IDs and bus names are data. On a plain object "constructor" or
// "__proto__" would find inherited members, so these maps have no prototype
// and are only read through their own keys.
function empty() {
    return Object.create(null);
}

function has(map, key) {
    return !!map && Object.prototype.hasOwnProperty.call(map, key);
}

function get(map, key, fallback) {
    return has(map, key) ? map[key] : fallback;
}

// A changed copy; published maps are never edited.
function put(map, key, value) {
    var next = empty();
    for (var name of Object.keys(map || {}))
        next[name] = map[name];
    next[key] = value;
    return next;
}
