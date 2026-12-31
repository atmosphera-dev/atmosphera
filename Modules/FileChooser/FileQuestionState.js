.pragma library
.import "../../Services/Files/FilePaths.js" as Paths

function deleteTitle(items, translate, plural) {
    return items.length === 1
        ? translate("widgets.file-picker.delete-file-title", {name: items[0].name})
        : plural("widgets.file-picker.delete-items-title", items.length);
}

function replacementLocation(path) {
    if (!path) return {name: "", folder: "/"};
    return {name: Paths.leaf(path), folder: Paths.leaf(Paths.parent(path)) || "/"};
}

function summary(items) {
    return {items: items.slice(0, 3), remaining: Math.max(0, items.length - 3)};
}

function details(item, size, date) {
    if (!item) return "";
    var parts = [];
    if (!item.directory && typeof item.size === "number" && Number.isFinite(item.size) && item.size >= 0)
        parts.push(size(item.size));
    if (item.modified !== undefined && item.modified !== null && Number.isFinite(Number(new Date(item.modified))))
        parts.push(date(item.modified));
    return parts.filter(text => text !== "").join(", ");
}
