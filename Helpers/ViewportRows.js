.pragma library

// For a long list inside a page that scrolls as a whole: which rows have to
// exist, and how tall the others would be.

// Where an item sits inside one of its ancestors. It reads each position on the
// way, so a binding that calls it follows all of them.
function offsetWithin(item, ancestor) {
    let offset = 0;
    for (let at = item; at && at !== ancestor; at = at.parent)
        offset += at.y;
    return offset;
}

// The first and last row between top and bottom, or {first: 0, last: -1}.
function inView(heights, spacing, top, bottom) {
    const range = {first: 0, last: -1};
    let y = 0;
    heights.forEach(function (height, index) {
        if (y + height > top && y < bottom) {
            if (range.last < 0)
                range.first = index;
            range.last = index;
        }
        y += height + spacing;
    });
    return range;
}

// How many lines a wrapped text takes when it may have two at most.
// advanceWidth gives the width of a text on a single line.
function lineCount(text, width, advanceWidth) {
    if (!text)
        return 0;
    return text.includes("\n") || advanceWidth(text) > width ? 2 : 1;
}
