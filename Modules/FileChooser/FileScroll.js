// One buffered line on either side of the visible lines, in either view axis.
function shownRange(offset, extent, cellExtent, perLine, count) {
  if (count <= 0 || cellExtent <= 0 || extent <= 0 || perLine <= 0)
    return {first: 0, last: -1};
  var firstLine = Math.max(0, Math.floor(Math.max(0, offset) / cellExtent) - 1);
  var lastLine = Math.ceil((Math.max(0, offset) + extent) / cellExtent);
  return {first: Math.min(count, firstLine * perLine), last: Math.min(count - 1, (lastLine + 1) * perLine - 1)};
}
