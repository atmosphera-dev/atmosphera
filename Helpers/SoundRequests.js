.pragma library

// The sounds playing now. A request keeps its identity from the first player
// through its fallback until it ends. A player belongs to one attempt of one
// request, so a late event from an earlier attempt cannot end a newer one.
function create() {
    return {next: 1, live: new Map()};
}

function fileUrl(path) {
    return "file://" + path.split("/").map(encodeURIComponent).join("/");
}

// Options: url, volume, repeat, ended, and `fallback`, the path to try once if
// this sound cannot play, or "".
function add(registry, path, options) {
    const request = {
        id: registry.next++, path: path, url: options.url, volume: options.volume, repeat: options.repeat, ended: options.ended,
        fallback: options.repeat || options.fallback === path ? "" : options.fallback, player: null, attempt: 0
    };
    registry.live.set(request.id, request);
    return request;
}

function find(registry, id) {
    return registry.live.get(id) || null;
}

function isCurrent(registry, request, attempt) {
    return registry.live.get(request.id) === request && request.attempt === attempt;
}

// Moves a failed request on to its fallback. Returns false if it has none left.
function useFallback(request) {
    if (!request.fallback)
        return false;
    request.url = fileUrl(request.fallback);
    request.fallback = "";
    return true;
}

// Ends a request. Returns it the first time only.
function remove(registry, request) {
    return registry.live.delete(request.id) ? request : null;
}

// Requests for one path, or all of them without a path.
function matching(registry, path, repeatingOnly) {
    return Array.from(registry.live.values()).filter(request => (!path || request.path === path) && (!repeatingOnly || request.repeat));
}
