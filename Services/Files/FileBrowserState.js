.pragma library

// Pure decisions behind FileBrowser: what a folder check said, what a health
// check means for the published folder, and how a navigation enters history.

// Anything but a complete, successful answer means the folder is unavailable.
function checkAnswer(result) {
    try {
        var answer = JSON.parse(result.stdout);
        if (result.success && (answer.ok === false || (answer.ok === true && typeof answer.path === "string" && answer.path[0] === "/")))
            return answer;
    } catch (error) {
        // Reported below.
    }
    return { "ok": false, "reason": "unavailable" };
}

// broken: the published folder's own health check has failed before. An error
// from elsewhere, such as a refused navigation, is not this folder's to clear.
function healthAction(answer, path, broken) {
    if (!answer.ok)
        return answer.missing && answer.parent && answer.parent !== path ? "leave" : "report";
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
            "path": navigation.path, "source": navigation.source, "hidden": navigation.hidden,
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
