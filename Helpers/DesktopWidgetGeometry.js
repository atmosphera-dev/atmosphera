.pragma library

// The default labeled shortcut is four columns by six rows. Coordinates are
// relative to the full output in logical pixels; Qt handles output scaling.
var shortcutWidth = 80;
var shortcutHeight = 108;
var cellWidth = shortcutWidth / 4;
var cellHeight = shortcutHeight / 6;

function shortcutSize(scale, showLabel, gridEnabled) {
    var width = shortcutWidth * scale;
    var height = (showLabel ? shortcutHeight : shortcutWidth) * scale;
    return {
        width: gridEnabled ? Math.ceil(width / cellWidth) * cellWidth : width,
        height: gridEnabled ? Math.ceil(height / cellHeight) * cellHeight : height
    };
}

function coordinate(value, cell, gridEnabled, minimum, maximum) {
    if (!gridEnabled)
        return Math.round(Math.max(minimum, Math.min(value, maximum)));
    var first = Math.ceil(minimum / cell);
    var last = Math.floor(maximum / cell);
    return Math.max(first, Math.min(Math.round(value / cell), last)) * cell;
}

function position(x, y, gridEnabled, minX, minY, maxX, maxY) {
    return {
        x: coordinate(x, cellWidth, gridEnabled, minX, maxX),
        y: coordinate(y, cellHeight, gridEnabled, minY, maxY)
    };
}

function centeredPosition(x, y, width, height, tile, gridEnabled) {
    return position(x - tile.width / 2, y - tile.height / 2, gridEnabled,
                    0, 0, Math.max(0, width - tile.width), Math.max(0, height - tile.height));
}
