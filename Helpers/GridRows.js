.pragma library

// Whether the selected cell sits in the first or last visible row of a GridView.
// Rows are half-open: a row that starts exactly at the bottom edge is not visible.
// layout: index, count, leftToRight, width, height, cellWidth, cellHeight, contentY,
// originY and the four margins, all read from the native grid.
function selectionEdges(layout) {
  const none = {first: false, last: false};
  const sizes = [layout.width, layout.height, layout.cellWidth, layout.cellHeight];
  if (!sizes.every(size => Number.isFinite(size) && size > 0) || !Number.isFinite(layout.contentY - layout.originY))
    return none;
  if (!(layout.index >= 0 && layout.index < layout.count))
    return none;

  let row, rows;
  if (layout.leftToRight) {
    const columns = cellsPerLine(layout.width - layout.leftMargin - layout.rightMargin, layout.cellWidth);
    row = Math.floor(layout.index / columns);
    rows = Math.ceil(layout.count / columns);
  } else {
    const perColumn = cellsPerLine(layout.height - layout.topMargin - layout.bottomMargin, layout.cellHeight);
    row = layout.index % perColumn;
    rows = Math.min(layout.count, perColumn);
  }

  // Fractional cell sizes leave rounding dust on an exact row edge.
  const dust = 1e-6;
  const top = (layout.contentY - layout.originY) / layout.cellHeight;
  const bottom = top + layout.height / layout.cellHeight;
  const first = Math.max(0, Math.floor(top + dust));
  const last = Math.min(rows, Math.ceil(bottom - dust)) - 1;
  if (first > last)
    return none;
  return {first: row === first, last: row === last};
}

function cellsPerLine(length, cell) {
  return Math.max(1, Math.floor(length / cell));
}
