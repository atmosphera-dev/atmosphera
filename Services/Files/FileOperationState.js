.pragma library

function validName(name) {
    return typeof name === "string" && name !== "" && ![".", ".."].includes(name)
        && !name.includes("/") && !name.includes("\u0000");
}

function reason(kind, code, status) {
    // Both messages promise nothing was deleted. Only a confirmed untouched
    // item can make that promise, including a mounted item in a partial batch.
    if (code === "mounted" && status !== "untouched")
        return "unavailable";
    if (["exists", "invalid", "permission", "missing", "changed", "mounted"].includes(code))
        return code;
    if (code === "read-only") return "readonly";
    if (code === "name-too-long") return "long";
    // This text promises nothing was deleted. Never use it for an uncertain
    // move or for an item which was only partly moved.
    return kind === "trash" && status === "untouched" ? "trash" : "unavailable";
}

// No UI or filesystem access. Translation is an input so the complete message
// policy, including uncertain results, can be checked without a live operation.
function message(kind, result, translate) {
    if (result.status === "done") return "";
    var items = (result.items || []).filter(item => item.status !== "done");
    if (!items.length)
        items = [{code: result.code, status: result.status, location: result.location, places: result.places}];
    return items.map(function(item) {
        var key = reason(kind, item.code || result.code, item.status);
        var prefix = kind === "create" ? "create-folder-" : "operation-";
        if (kind === "create" && !["invalid", "exists", "permission", "readonly", "long"].includes(key))
            key = "unavailable";
        var text = translate(prefix + key);
        if (kind !== "create" && item.location && item.location.name)
            text = item.location.name + ": " + text;
        if (item.status === "partial" || item.status === "unknown") {
            var places = (item.places || []).map(place => place.text);
            text += " " + translate("operation-look", {places: places.join(", ")});
        }
        return text;
    }).join("\n");
}

function confirmation(result) {
    var items = result.items || [];
    if (result.status !== "done" || !items.length || items.some(item => !item.exists || !item.entry || item.code))
        return null;
    return items.map(item => item.entry);
}

function inspectionError(result) {
    return {
        status: "failed",
        code: result.code || "missing",
        location: result.location,
        items: (result.items || []).filter(item => !item.exists || !item.entry || item.code)
            .map(item => ({location: item.location, status: "untouched", code: item.code || "missing"}))
    };
}
