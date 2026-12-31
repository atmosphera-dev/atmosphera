.pragma library

// Positions and sizes along a dock. 0 is where the resting row starts, and a
// magnified row may start before it. A row's kind is "divider" or "separator", which
// are lines, "closed" for an entry without a place, or anything else, an icon. A layout is
// {cells: [{start, length}], start, length}; its cells touch.

// In icon sizes.
const ICON_CELL = 1.2;
const DIVIDER_CELL = 0.4;
// How far from the pointer icons still grow.
const REACH = 3 * ICON_CELL;

// The scale of an icon that is being dragged.
const LIFTED = 1.1;
// How high a starting app's icon jumps, in icon sizes.
const BOUNCE = 0.5;

function cellUnits(kind) {
  if (kind === "closed")
    return 0;
  return kind === "divider" || kind === "separator" ? DIVIDER_CELL : ICON_CELL;
}

function restLayout(kinds, iconSize) {
  const cells = [];
  let end = 0;
  for (const kind of kinds) {
    const length = cellUnits(kind) * iconSize;
    cells.push({start: end, length: length});
    end += length;
  }
  return {cells: cells, start: 0, length: end};
}

// Distance from the pointer after magnifying. This is the integral of a cosine
// bump, so it always increases and leaves 0 at 0: the pointer stays on the same
// spot of the same icon, and the resting row can answer every hit test.
function spread(distance, gain, reach) {
  const near = Math.max(-reach, Math.min(reach, distance));
  return distance + gain / 2 * (near + reach / Math.PI * Math.sin(Math.PI * near / reach));
}

// `peak` is the largest scale, `amount` how much of it applies (0 to 1). A
// cursor beside the row counts as being on the row's nearest end, so the point
// that stays in place is that end.
function magnify(rest, cursor, peak, amount, iconSize) {
  const gain = (peak - 1) * amount;
  // Exactly the resting numbers, so rounding can't start a position animation.
  if (gain === 0 || !rest.cells.length)
    return rest;
  const pointer = Math.max(0, Math.min(rest.length, cursor));
  const shownAt = x => pointer + spread(x - pointer, gain, REACH * iconSize);
  const start = shownAt(0);
  let end = start;
  const cells = rest.cells.map(cell => {
    const from = end;
    end = shownAt(cell.start + cell.length);
    return {start: from, length: end - from};
  });
  return {cells: cells, start: start, length: end - start};
}

// The entry under the cursor. Beside the row that is the nearest end; -1 when
// the row is empty. Pass the resting layout.
function cellAt(rest, cursor) {
  const last = rest.cells.length - 1;
  for (let i = 0; i < last; i++) {
    if (cursor < rest.cells[i + 1].start)
      return i;
  }
  return last;
}

function shownIconSize(rest, shown, index, iconSize) {
  return iconSize * shown.cells[index].length / rest.cells[index].length;
}

// The largest whole size up to `wanted` that keeps the magnified row, plus
// `padding` at each end, within `available` wherever the pointer is. A small icon
// can still be reached, one outside the screen can't.
function fitIconSize(wanted, kinds, available, peak, padding) {
  const units = kinds.reduce((sum, kind) => sum + cellUnits(kind), (peak - 1) * REACH);
  // The small addend keeps an exact fit from rounding down to the next size.
  const fitting = units > 0 ? (available - 2 * padding) / units + 1e-6 : wanted;
  return Math.max(1, Math.floor(Math.min(wanted, fitting)));
}

// Where on an entry `length` long, in the middle of its cell, the cursor is: 0 at its
// start, 1 at its end.
function grabbed(rest, index, cursor, length) {
  const cell = rest.cells[index];
  return (cursor - cell.start - (cell.length - length) / 2) / length;
}

// The middle of an entry `length` long that was taken `grab` of that from its start.
function heldMiddle(pointer, grab, length) {
  return pointer + (0.5 - grab) * length;
}

// The slot from `first` to `last` whose center is nearest to the cursor.
function dropIndex(rest, cursor, first, last) {
  const distance = index => Math.abs(rest.cells[index].start + rest.cells[index].length / 2 - cursor);
  let nearest = first;
  for (let i = first + 1; i <= last; i++) {
    if (distance(i) < distance(nearest))
      nearest = i;
  }
  return nearest;
}

// The hovered entry and its neighbours as shown: {start, length} along the dock
// and the hovered icon's size as `height`. null when the row is empty.
function hoverBand(rest, shown, cursor, iconSize) {
  const index = cellAt(rest, cursor);
  if (index < 0)
    return null;
  // A closed entry is nobody's neighbour
  const first = shown.cells.slice(0, index).reverse().find(cell => cell.length > 0) ?? shown.cells[index];
  const last = shown.cells.slice(index + 1).find(cell => cell.length > 0) ?? shown.cells[index];
  return {
    start: first.start,
    length: last.start + last.length - first.start,
    height: shownIconSize(rest, shown, index, iconSize)
  };
}

// The nearest place that starts on a whole device pixel.
function onPixel(place, pixelRatio) {
  return Math.round(place * pixelRatio) / pixelRatio;
}

// The first whole length from `length` on that is whole in device pixels too. A
// surface of another size is resampled on its way to the screen. Usual scales
// have one within 20.
function surfaceDepth(length, pixelRatio) {
  const first = Math.ceil(length);
  for (let depth = first; depth < first + 20; depth++) {
    if (Math.abs(depth * pixelRatio - Math.round(depth * pixelRatio)) < 1e-3)
      return depth;
  }
  return first;
}

// The icon theme size to ask for, in device pixels: the first usual one that
// needn't be enlarged. Smaller files are drawn for lists, not for a dock.
function themeSize(length, pixelRatio) {
  const pixels = Math.ceil(length * pixelRatio);
  return [48, 64, 96, 128, 256].find(size => size >= pixels) ?? 512;
}

function isVertical(position) {
  return position === "left" || position === "right";
}

// How deep the background is, and how far icons stand from its screen-edge side.
function thickness(iconSize) {
  return Math.round(iconSize * 1.5);
}

function edgePadding(iconSize) {
  return Math.floor((thickness(iconSize) - iconSize) / 2);
}

// Where a mark `depth` deep goes: centered between icon and screen-edge side, at
// least `margin` from that side. One that is deeper than that room lies over the
// icon, and one that is deeper than the background is drawn smaller.
function markFit(iconSize, depth, margin) {
  const room = thickness(iconSize), scale = Math.min(1, room / depth), shown = depth * scale;
  const distance = Math.max(margin, Math.round((edgePadding(iconSize) - shown) / 2));
  return {scale: scale, distance: Math.min(distance, room - shown)};
}

// How far icons reach from the background's screen-edge side at most: magnified
// and bouncing, or dragged out of the background.
function iconReach(iconSize, peak) {
  return Math.ceil(Math.max(thickness(iconSize) + iconSize * LIFTED, edgePadding(iconSize) + iconSize * (peak + BOUNCE)));
}

// Whether a dragged icon can be shown whole in the `room` beyond the background.
function fitsOutside(iconSize, room) {
  return room >= iconSize * LIFTED;
}

// How far an icon jumps when there is `room` beyond it.
function bounceHeight(iconSize, room) {
  return Math.max(0, Math.min(iconSize * BOUNCE, room));
}

// How far a point of a width x height area is from the dock's edge.
function edgeDistance(position, width, height, x, y) {
  switch (position) {
  case "left":
    return x;
  case "right":
    return width - x;
  case "top":
    return y;
  default:
    return height - y;
  }
}

// Where a dragged icon starts in one direction. It was taken `grab` icon sizes
// from its start, and all of it stays between 0 and `limit`.
function heldStart(pointer, grab, size, limit) {
  const margin = size * (LIFTED - 1) / 2;
  return Math.max(margin, Math.min(limit - margin - size, pointer - grab * size));
}

// Whether a point is more than `margin` past the background's ends or its far
// side. Towards the screen edge everything is the dock's.
function isAway(along, distance, start, length, depth, margin) {
  return distance > depth + margin || along < start - margin || along > start + length + margin;
}

// The whole dock's length at rest.
function dockLength(kinds, iconSize, padding) {
  return Math.round(restLayout(kinds, iconSize).length) + 2 * padding;
}

// The rectangle at `start` along the dock's edge of a width x height area,
// `distance` away from that edge and `depth` deep.
function edgeRect(position, width, height, start, length, distance, depth) {
  const far = position === "bottom" || position === "right";
  const across = far ? (isVertical(position) ? width : height) - distance - depth : distance;
  return isVertical(position) ? {x: across, y: start, width: depth, height: length} : {x: start, y: across, width: length, height: depth};
}

// The smallest rectangle around both; either can be null.
function unitedRect(a, b) {
  if (!a || !b)
    return a || b || null;
  const x = Math.min(a.x, b.x), y = Math.min(a.y, b.y);
  return {
    x: x,
    y: y,
    width: Math.max(a.x + a.width, b.x + b.width) - x,
    height: Math.max(a.y + a.height, b.y + b.height) - y
  };
}

// Where a surface that keeps clear of the bar starts along its edge. `bar` is
// the bar's position, `frame` what a framed bar takes from the other edges. A
// surface the compositor placed before the bar has the whole edge.
function reservedStart(position, bar, screenLength, surfaceLength, frame) {
  if (surfaceLength >= screenLength)
    return 0;
  return bar === (isVertical(position) ? "top" : "left") ? screenLength - surfaceLength - frame : frame;
}
