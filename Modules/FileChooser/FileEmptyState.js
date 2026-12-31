.pragma library
.import "../../Services/Files/FilePaths.js" as Paths

// Rows can be retained while the next folder is read or a navigation is refused.
// A displayed-folder failure replaces no rows; refused navigation remains a line.
function state(input) {
    if (input.status === "loading" || input.arranging)
        return "";
    if (input.unavailable)
        return "unavailable";
    if (input.count > 0)
        return "";
    if (input.filter)
        return "filtered";
    if (!input.showHidden && input.hiddenCount > 0)
        return "hidden";
    if (input.foldersOnly && input.excludedCount > 0)
        return "folders";
    return "empty";
}

function filterLabel(query, saveQuery) {
    return [query, saveQuery].filter(value => !!value).join(" / ");
}

function folderName(path) {
    return Paths.leaf(path.replace(/\/+$/, "")) || "/";
}

function reasonSentence(reason) {
    return reason ? reason.charAt(0).toLocaleUpperCase() + reason.slice(1) : "";
}

// An unavailable folder is explained in its place, and the line under it can say
// what an operation left behind. That comes later, so it is announced instead.
function announcedError(request, folder, operation, unavailable) {
    return request || (unavailable && operation) || folder || operation;
}
