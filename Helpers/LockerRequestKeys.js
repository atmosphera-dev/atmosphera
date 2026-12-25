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
    var change = empty();
    change[key] = value;
    return putAll(map, change);
}

// Copies once, however many entries change.
function putAll(map, changes) {
    var next = empty();
    for (var source of [map || {}, changes])
        for (var name of Object.keys(source))
            next[name] = source[name];
    return next;
}
