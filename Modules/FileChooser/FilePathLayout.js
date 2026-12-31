// Widths include each segment's own subfolder slot. Keep a trailing editor
// target even when every folder fits; only a leading prefix may collapse.
function visibleSegments(widths, available, overflowWidth, gap, editorWidth) {
  if (!widths.length)
    return { first: 0, count: 0, overflow: false };
  var total = widths.reduce((sum, width) => sum + width + gap, editorWidth);
  if (total <= available)
    return { first: 0, count: widths.length, overflow: false };
  var first = widths.length - 1;
  var used = editorWidth + overflowWidth + gap + widths[first] + gap;
  while (first > 1 && used + widths[first - 1] + gap <= available) {
    first--;
    used += widths[first] + gap;
  }
  // A single oversized segment still has to name the current folder.
  return { first: first, count: widths.length - first, overflow: first > 0 };
}

// The minimum is independent of the current fit and the assigned row width.
// Only the current folder may be elided when even this minimum is oversized.
function minimumWidth(widths, overflowWidth, gap, editorWidth, leafLimit) {
  if (!widths.length)
    return editorWidth;
  return (widths.length > 1 ? overflowWidth + gap : 0)
      + Math.min(widths[widths.length - 1], leafLimit) + gap + editorWidth;
}
