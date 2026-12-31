.pragma library

// Pure policy at the Fio boundary. Disk reads, filtering and sorting belong to Fio.
function navigationPath(path, home) {
    if (typeof path !== "string" || path.includes("\u0000"))
        return null;
    if (path === "~" || path.startsWith("~/"))
        return home + path.slice(1);
    return path.startsWith("/") || /^file:/i.test(path) ? path : null;
}

function typeFilter(filter) {
    return (filter && filter[1] || []).filter(rule => rule[0] === 0 || rule[0] === 1)
        .map(rule => rule[0] === 0 ? {glob: rule[1]} : {mime: rule[1]});
}

function folderReason(code) {
    if (code === "not-a-folder")
        return "not-folder";
    return ["missing", "permission", "link-loop", "name-too-long"].includes(code) ? code : "unavailable";
}

function folderUnavailable(status, path, healthCode, count, errorOwner) {
    return status === "error" && (!path
        || (errorOwner === "health" && !!healthCode && count === 0));
}

// A refused navigation isn't the loaded folder's error to clear.
function healthAction(code, nearest, path, broken) {
    if (code)
        return code === "missing" && nearest && nearest !== path ? "leave" : "report";
    return broken ? "recover" : "none";
}

// The one published folder. navigation.historyIndex selects an existing entry;
// otherwise a different path is appended after the current one.
function publish(current, navigation) {
    var history = current ? current.history : [];
    var index = current ? current.index : -1;
    var restore = null;
    if (navigation.historyIndex >= 0) {
        index = navigation.historyIndex;
        restore = history[index].state;
    } else if (!current || navigation.path !== current.path) {
        history = history.slice(0, index + 1).concat([{ "path": navigation.path, "state": {} }]);
        index = history.length - 1;
    }
    return {
        "restore": restore,
        "publication": {
            "path": navigation.path,
            "history": history, "index": index
        }
    };
}

function rememberState(publication, key, value) {
    var history = publication.history.slice(), entry = history[publication.index];
    history[publication.index] = { "path": entry.path, "state": Object.assign({}, entry.state, { [key]: value }) };
    return Object.assign({}, publication, { "history": history });
}

// Two snapshots of one row. Another file's change must not reload a preview.
function sameEntry(a, b) {
    if (!a || !b)
        return a === b;
    return a.path === b.path && a.kind === b.kind && a.directory === b.directory && a.size === b.size
        && String(Number(a.modified)) === String(Number(b.modified));
}
