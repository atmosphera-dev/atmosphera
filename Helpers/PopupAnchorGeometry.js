.pragma library

function isAnchorRectCurrent(expectedRect, liveRect, barRect, workArea, isBarHost, isPointAnchor) {
    if (!liveRect || !Number.isFinite(liveRect.x) || !Number.isFinite(liveRect.y)
            || !Number.isFinite(liveRect.width) || !Number.isFinite(liveRect.height)
            || liveRect.width < 0 || liveRect.height < 0)
        return false;
    if (!isBarHost)
        return liveRect === expectedRect;

    const {x, y, width, height} = liveRect;
    const isPoint = width === 0 || height === 0;
    if (isPoint && !isPointAnchor)
        return false;

    for (const bounds of [barRect, workArea]) {
        const right = bounds.x + bounds.width;
        const bottom = bounds.y + bounds.height;
        const intersects = isPoint
            ? x >= bounds.x && x <= right && y >= bounds.y && y <= bottom
            : x < right && x + width > bounds.x && y < bottom && y + height > bounds.y;
        if (!intersects)
            return false;
    }
    return true;
}
