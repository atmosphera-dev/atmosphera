.pragma library

function dimension(value) {
    return Number.isFinite(value) ? Math.max(0, value) : 0;
}

function within(value, minimum, maximum) {
    return Math.max(minimum, Math.min(value, maximum));
}

function quarterVisibleMinimum(extent) {
    return extent / 4;
}

// A rounded coordinate must still land within the admissible interval. If
// that interval contains no grid line, the nearest bounded pixel wins.
function quantizedCoordinate(value, step, minimum, maximum) {
    const preferred = Number.isFinite(value) ? value : 0;
    if (Number.isFinite(step) && step > 0) {
        const first = Math.ceil(minimum / step);
        const last = Math.floor(maximum / step);
        if (first <= last)
            return within(Math.round(preferred / step), first, last) * step;
    }
    return within(Math.round(preferred), minimum, maximum);
}

function fitAxis(value, extent, bound, step, policy, forceSnap) {
    if (bound <= 0)
        return 0;
    const rounded = Number.isFinite(value) ? Math.round(value) : 0;
    if (policy === "quarter" && extent > 0) {
        const visible = quarterVisibleMinimum(extent);
        return quantizedCoordinate(value, step, visible - extent, bound - visible);
    }
    if (policy === "recover" && extent > 0 && Number.isFinite(value) && value < bound && value + extent > 0)
        return value;
    const maximum = bound - extent;
    if (!forceSnap && rounded >= 0 && rounded <= maximum)
        return rounded;
    return quantizedCoordinate(value, step, 0, maximum);
}

// Center an extent in the part of an item that a viewport shows, without
// leaving the item. All values are on one axis, in the item's coordinates.
// Like a centering anchor, the result is a whole pixel, so that text stays sharp.
function centeredInView(extent, length, viewStart, viewLength) {
    if (extent >= length)
        return Math.round((length - extent) / 2);
    const start = Math.max(0, viewStart);
    const end = Math.min(length, viewStart + viewLength);
    return Math.round(within((start + end - extent) / 2, 0, length - extent));
}

// Coordinates are viewport-local logical pixels. Policies: full containment
// (default), quarter-visible constraint for active drags, or full containment
// only on wholly hidden axes (recover). Extent caps are presentation-only.
function fitViewportRect(preferred, viewport, options) {
    const width = dimension(viewport.width);
    const height = dimension(viewport.height);
    if (width === 0 || height === 0)
        return {x: 0, y: 0, width: 0, height: 0};
    const naturalWidth = dimension(preferred.width);
    const naturalHeight = dimension(preferred.height);
    const ratio = options?.preserveAspect ? Math.min(1, naturalWidth > 0 ? width / naturalWidth : 1, naturalHeight > 0 ? height / naturalHeight : 1) : 1;
    const fittedWidth = Math.min(width, naturalWidth * ratio);
    const fittedHeight = Math.min(height, naturalHeight * ratio);
    // An oversized axis is always contained after reduction. Otherwise the
    // user could push most of the shrunken widget out of reach again.
    return {
        x: fitAxis(preferred.x, fittedWidth, width, options?.stepX, naturalWidth > width ? "full" : options?.policy, options?.forceSnap),
        y: fitAxis(preferred.y, fittedHeight, height, options?.stepY, naturalHeight > height ? "full" : options?.policy, options?.forceSnap),
        width: fittedWidth,
        height: fittedHeight
    };
}

// Room for a surface on one axis of its output, given what is taken at either
// end. A centered surface loses the larger end on both sides. An output whose
// size is not known yet limits nothing.
function availableExtent(total, startInset, endInset, centered) {
    if (!(total > 0))
        return Infinity;
    const taken = centered ? 2 * Math.max(startInset, endInset) : startInset + endInset;
    return Math.max(1, Math.floor(total - taken));
}

// The gap between a body and a surface that stands before its start or after its
// end: the wanted one, or what the output leaves of it. Negative without room.
function gapBeside(before, bodyStart, bodyExtent, extent, gap, total) {
    if (!(total > 0))
        return gap;
    return Math.min(gap, before ? bodyStart - extent : total - bodyStart - bodyExtent - extent);
}

// Uniform reduction that brings a whole surface into its available area.
function fitScale(width, height, availableWidth, availableHeight) {
    return Math.min(1, width > 0 ? availableWidth / width : 1, height > 0 ? availableHeight / height : 1);
}
