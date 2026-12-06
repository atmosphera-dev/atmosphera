.pragma library
.import "ViewportGeometry.js" as Viewport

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
    return Viewport.quantizedCoordinate(value, gridEnabled ? cell : 0, minimum, maximum);
}

function position(x, y, gridEnabled, minX, minY, maxX, maxY) {
    return {
        x: coordinate(x, cellWidth, gridEnabled, minX, maxX),
        y: coordinate(y, cellHeight, gridEnabled, minY, maxY)
    };
}

function centeredPosition(x, y, width, height, tile, gridEnabled) {
    const rect = Viewport.fitViewportRect({x: x - tile.width / 2, y: y - tile.height / 2, width: tile.width, height: tile.height},
                                          {width: width, height: height}, fitOptions(gridEnabled, "full", true));
    return {x: rect.x, y: rect.y};
}

// Legacy widgets painted at rounded logical coordinates before anchoring.
function savedLegacyRect(x, y, width, height) {
    return {x: Math.round(x), y: Math.round(y), width: width, height: height};
}

function fitOptions(gridEnabled, policy, forceSnap) {
    return {stepX: gridEnabled ? cellWidth : 0, stepY: gridEnabled ? cellHeight : 0,
            preserveAspect: true, policy: policy, forceSnap: forceSnap};
}

function fitLegacyRect(rect, viewport, gridEnabled) {
    return Viewport.fitViewportRect(rect, viewport, fitOptions(gridEnabled, "full", false));
}

function legacyRect(rect, viewport, gridEnabled, validMount) {
    return validMount ? {x: rect.x, y: rect.y, width: rect.width, height: rect.height}
        : fitLegacyRect(rect, viewport, gridEnabled);
}

function savedAxisValid(origin, extent, bound) {
    const visible = Viewport.quarterVisibleMinimum(extent);
    return Number.isFinite(origin) && Number.isFinite(extent) && Number.isFinite(bound)
        && extent > 0 && extent <= bound && origin >= visible - extent && origin <= bound - visible;
}

function savedPlacementValid(rect, viewport) {
    return savedAxisValid(rect.x, rect.width, viewport.width) && savedAxisValid(rect.y, rect.height, viewport.height);
}

// A bare plugin (false) is outside this placement contract. An unmeasured
// widget (null) isn't evidence of overflow, but it blocks conversion.
function legacyDisplayValid(owner, output, measurements, viewport) {
    return !!output && (owner === output || owner === "@main") && measurements.every(entry => !entry
        || savedPlacementValid(entry.placement ? rectFromAnchor(entry.placement, entry.savedRect, viewport) : entry.savedRect, viewport));
}

function legacyMountValid(owner, output, measurements, viewport) {
    return !measurements.includes(null) && legacyDisplayValid(owner, output, measurements, viewport);
}

function legacyPlacementEdits(measurements, viewport) {
    const edits = [];
    measurements.forEach((entry, index) => {
        if (entry && !entry.placement)
            edits.push({op: "set", index: index, field: "screenPlacement", value: anchorFromRect(entry.savedRect, viewport)});
    });
    return edits;
}

function isAnchor(value) {
    return value === "start" || value === "center" || value === "end";
}

function screenPlacement(widget) {
    const value = widget?.screenPlacement;
    return value && isAnchor(value.xAnchor) && isAnchor(value.yAnchor) && Number.isFinite(value.xOffset)
        && Number.isFinite(value.yOffset) && Number.isFinite(value.viewportWidth) && value.viewportWidth > 0
        && Number.isFinite(value.viewportHeight) && value.viewportHeight > 0 ? value : null;
}

function fitAnchoredRect(rect, viewport, gridEnabled) {
    return Viewport.fitViewportRect(rect, viewport, fitOptions(gridEnabled, "recover", false));
}

function fitDragRect(rect, viewport, gridEnabled) {
    return Viewport.fitViewportRect(rect, viewport, fitOptions(gridEnabled, "quarter", true));
}

function axisAnchor(origin, size, extent) {
    const center = origin + size / 2;
    return center < extent / 3 ? "start" : center > extent * 2 / 3 ? "end" : "center";
}

function anchorOrigin(anchor, size, extent) {
    if (anchor === "end")
        return extent - size;
    if (anchor === "center")
        return (extent - size) / 2;
    return 0;
}

// A fitted drop chooses its anchor from the painted footprint but resolves its
// offset against the natural size, so it keeps the same origin until it grows.
function anchorFromRect(rect, viewport, naturalSize = rect) {
    const x = axisAnchor(rect.x, rect.width, viewport.width);
    const y = axisAnchor(rect.y, rect.height, viewport.height);
    return {
        xAnchor: x,
        yAnchor: y,
        xOffset: rect.x - anchorOrigin(x, naturalSize.width, viewport.width),
        yOffset: rect.y - anchorOrigin(y, naturalSize.height, viewport.height),
        viewportWidth: viewport.width,
        viewportHeight: viewport.height
    };
}

function rectFromAnchor(placement, size, viewport) {
    return {
        x: anchorOrigin(placement.xAnchor, size.width, viewport.width) + placement.xOffset,
        y: anchorOrigin(placement.yAnchor, size.height, viewport.height) + placement.yOffset,
        width: size.width,
        height: size.height
    };
}
