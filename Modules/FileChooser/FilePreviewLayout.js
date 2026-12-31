.pragma library

// Navigation/filtering is an intent to use the listing. A re-sort or watched
// update can retain the preview, but never a row that no longer exists.
function closesFor(reason, item) {
    return reason === "navigation" || reason === "filter" || reason === "create" || !item;
}

// Creating a folder and filtering put the focus into their own field.
function returnsFocus(reason) {
    return reason === "navigation" || reason === "listing";
}

function neighbors(index, count) {
    return {previous: index > 0 && index < count, next: index >= 0 && index + 1 < count};
}

function typeLabel(item, extension, translate) {
    if (!item) return "";
    if (item.directory) return translate("widgets.file-picker.folder");
    var suffix = extension(item.name);
    return suffix ? translate("widgets.file-picker.file-format", {extension: suffix.toUpperCase()}) : "";
}

function details(item, type, dimensions, size, date) {
    if (!item) return "";
    var parts = [type];
    if (dimensions && Number.isFinite(dimensions.width) && Number.isFinite(dimensions.height)
        && dimensions.width > 0 && dimensions.height > 0)
        parts.push(dimensions.width + " x " + dimensions.height);
    if (!item.directory)
        parts.push(size(item.size));
    parts.push(date(item.modified));
    return parts.filter(text => text !== "").join(", ");
}
