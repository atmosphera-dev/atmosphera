.pragma library

// Pure admission and projection of the chooser's remembered state. Every
// function returns a new snapshot; inputs from disk or callers are never kept.
var recentLimit = 10;
var knownFields = ["appFolders", "sharedFolder", "recent", "recentTimes", "preferences"];

function isRecord(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isFolderPath(value) {
    return typeof value === "string" && value[0] === "/" && !value.includes("\u0000");
}

// App ids and paths are data. A map without a prototype cannot answer for
// "constructor" or "__proto__".
function admitMap(value, accepts) {
    var result = Object.create(null);
    if (isRecord(value))
        for (var key of Object.keys(value))
            if (accepts(key, value[key]))
                result[key] = value[key];
    return result;
}

function admitRecent(value) {
    if (!Array.isArray(value))
        return [];
    return value.filter((path, index) => isFolderPath(path) && value.indexOf(path) === index).slice(0, recentLimit);
}

function admitViews(value) {
    var result = {};
    if (typeof value.mode === "string")
        result.mode = value.mode;
    if (isRecord(value.zooms))
        result.zooms = Object.assign({}, value.zooms);
    if (typeof value.thumbnails === "boolean")
        result.thumbnails = value.thumbnails;
    if (Array.isArray(value.columns))
        result.columns = value.columns.slice();
    for (var key of ["width", "height"])
        if (typeof value[key] === "number")
            result[key] = value[key];
    return result;
}

// Ranges and view defaults belong to FileViewSettings.restore. This only keeps
// the fields a request reads, each with a type it can use.
function admitPreferences(value) {
    var result = {
        "view": "grid", "sortKey": "name", "sortDescending": false, "showHidden": false
    };
    if (!isRecord(value))
        return result;
    if (typeof value.view === "string")
        result.view = value.view;
    if (["name", "size", "type", "modified"].includes(value.sortKey))
        result.sortKey = value.sortKey;
    for (var key of ["sortDescending", "showHidden", "saveFilter", "autoExtension"])
        if (typeof value[key] === "boolean")
            result[key] = value[key];
    if (isRecord(value.views))
        result.views = admitViews(value.views);
    return result;
}

// Each field stands alone: one malformed value never discards its siblings.
function admit(text) {
    var stored = null;
    try {
        stored = JSON.parse(text);
    } catch (error) {
        // An absent or damaged cache is the empty snapshot.
    }
    if (!isRecord(stored))
        stored = {};
    var recent = admitRecent(stored.recent);
    return {
        "appFolders": admitMap(stored.appFolders, (id, path) => isFolderPath(path)),
        "sharedFolder": isFolderPath(stored.sharedFolder) ? stored.sharedFolder : "",
        "recent": recent,
        "recentTimes": admitMap(stored.recentTimes, (path, time) => recent.includes(path) && typeof time === "number" && isFinite(time) && time >= 0),
        "preferences": admitPreferences(stored.preferences),
        "unknown": admitMap(stored, key => !knownFields.includes(key))
    };
}

// Every remembered folder that needs a filesystem check, once each.
function candidates(data) {
    var paths = data.recent.concat(Object.keys(data.appFolders).map(id => data.appFolders[id]), [data.sharedFolder]);
    return paths.filter((path, index) => path !== "" && paths.indexOf(path) === index);
}

// The validator's reply, restricted to what it was asked about. Null means it
// did not answer.
function validated(result, asked) {
    if (!result.success)
        return null;
    try {
        var paths = JSON.parse(result.stdout);
        return Array.isArray(paths) ? asked.filter(path => paths.includes(path)) : null;
    } catch (error) {
        return null;
    }
}

function remember(data, valid, appId, folder, preferences, now) {
    var apps = admitMap(data.appFolders, () => true);
    if (appId)
        apps[appId] = folder;
    var recent = [folder].concat(data.recent.filter(path => path !== folder && valid.includes(path))).slice(0, recentLimit);
    var times = Object.create(null);
    for (var path of recent)
        times[path] = path === folder ? now : (data.recentTimes[path] || 0);
    return {
        "appFolders": apps,
        "sharedFolder": folder,
        "recent": recent,
        "recentTimes": times,
        "preferences": preferences ? admitPreferences(preferences) : data.preferences,
        "unknown": data.unknown
    };
}

function serialize(data) {
    var stored = admitMap(data.unknown, () => true);
    for (var field of knownFields)
        stored[field] = data[field];
    return JSON.stringify(stored, null, 2) + "\n";
}
