.pragma library

function modelRows(entries) {
    return entries.map(function fileRow(entry) {
        return { filePath: entry.path, fileUrl: "file://" + entry.path.split("/").map(encodeURIComponent).join("/") };
    });
}

function highlightPath(model, index, preserve) {
    return preserve && index >= 0 && index < model.count ? model.get(index).filePath : "";
}

function pathIndex(model, path) {
    for (let i = 0; i < model.count; i++) {
        if (model.get(i).filePath === path)
            return i;
    }
    return -1;
}

function rowCount(base, infinite, width, itemWidth) {
    if (!infinite || base === 0)
        return base;
    const minCount = Math.ceil((width > 0 ? width : 2560) / itemWidth) + 6;
    return Math.max(base, base * Math.ceil(minCount / base));
}

function focusIndex(model, path, count) {
    if (count <= 0)
        return -1;
    return Math.min(Math.max(path ? pathIndex(model, path) : -1, 0), count - 1);
}

function keyAction(key, confirming, infinite) {
    if (confirming >= 0)
        return "consume";
    if (key === Qt.Key_Escape)
        return "close";
    if (key === Qt.Key_Left || key === Qt.Key_H)
        return "previous";
    if (key === Qt.Key_Right || key === Qt.Key_L)
        return "next";
    if (!infinite && key === Qt.Key_Home)
        return "first";
    if (!infinite && key === Qt.Key_End)
        return "last";
    if (key === Qt.Key_Return || key === Qt.Key_Enter)
        return "pick";
    return "";
}

// null means use the view's native increment/decrement (and its animation).
function listStep(index, count, forward, wraps) {
    if (forward ? index < count - 1 : index > 0)
        return null;
    return wraps ? (forward ? 0 : count - 1) : index;
}

function holdIndex(enabled, current, held) {
    return enabled ? current : held;
}

function selectedScale(configured) {
    const scale = configured !== undefined ? parseFloat(configured) : 108;
    return scale > 10 ? scale / 100 : scale;
}

// The room a centered tile takes once it is scaled and slanted. The slant moves
// one side farther from the center than the other, so the farther one counts twice.
function tileFootprint(width, height, scale, skew) {
    return { width: scale * width + Math.abs(skew) * height * (1 + scale), height: scale * height };
}

function distance(index, current, infinite, count) {
    const distance = Math.abs(index - current);
    return infinite ? (count <= 1 ? 0 : Math.min(distance, count - distance)) : distance;
}

function duplicateOpacity(index, current, infinite, base, count) {
    if (!infinite || base <= 0 || base >= count)
        return 1;
    const offset = ((index % base) - (current % base) + base) % base;
    let target;
    if (offset === 0)
        target = current;
    else if (offset <= Math.floor((base - 1) / 2))
        target = (current + offset) % count;
    else if (base - offset <= Math.floor(base / 2))
        target = (current - (base - offset) + count) % count;
    else
        return 0;
    return index === target ? 1 : 0;
}

function visualOffset(index, current, infinite, count, distance, expand, held, extra, heldExtra) {
    if ((!expand && held < 0) || held === index || distance === 0)
        return 0;
    const space = held >= 0 ? heldExtra : extra;
    let delta = index - current;
    if (infinite) {
        if (delta > count / 2)
            delta -= count;
        else if (delta < -count / 2)
            delta += count;
    }
    return delta > 0 ? space / 2 : -(space / 2);
}

function cardScale(confirmed, otherConfirming, hovered, falloff, selected) {
    const base = 0.75;
    const range = selected - base;
    if (confirmed)
        return 1.6;
    if (otherConfirming)
        return (base + range * falloff) * 0.8;
    return base + (hovered ? range + 0.20 : range) * falloff;
}

function cardOpacity(confirmed, otherConfirming, hovered, falloff, duplicateOpacity) {
    return (confirmed || otherConfirming ? 0 : hovered ? 1 : 0.1 + 0.9 * falloff) * duplicateOpacity;
}
