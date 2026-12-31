.pragma library

// A covered preview retains only the active view's model and scroll position.
// Other hidden surfaces still release their delegate graphs as before.
function retainsView(visible, retained, mode, currentMode) {
    return visible || (retained && mode === currentMode);
}

// Only selected snapshots are reduced, never the directory's listing.
// Missing facts and folders are not zero-byte files.
function selectionSummary(entries) {
  var count = 0, bytes = 0, known = true;
  for (var entry of entries) {
    if (entry && entry.directory) {
      known = false;
      continue;
    }
    count++;
    if (!entry || typeof entry.size !== "number" || !Number.isFinite(entry.size) || entry.size < 0)
      known = false;
    else
      bytes += entry.size;
  }
  return { count: count, bytes: count && known ? bytes : null };
}

// One cell contract for painting, navigation, bands and scrolling. The artwork
// is at least 3:2 at the minimum cell width; spare width belongs to every cell.
function tileGeometry(available, iconSize, padding, gap, lineHeight) {
  var minimumWidth = iconSize * 1.5 + padding * 2 + gap;
  var columns = Math.max(1, Math.floor(Math.max(0, available) / minimumWidth));
  var cellWidth = Math.max(0, available) / columns;
  var cellHeight = iconSize + lineHeight * 2 + padding * 2 + gap * 2;
  return {
    columns: columns,
    minimumWidth: minimumWidth,
    cellWidth: cellWidth,
    cellHeight: cellHeight,
    tileWidth: Math.max(0, cellWidth - gap),
    tileHeight: cellHeight - gap,
    artworkWidth: Math.max(0, cellWidth - gap - padding * 2),
    artworkHeight: iconSize
  };
}

function boundedOptionWidth(natural, available) {
  return Math.max(0, Math.min(natural, available));
}

// Fio counts nonfolders (including broken links and special entries), not
// regular files alone. Typed queries also exclude folders, so omit the line.
function omittedItemCount(folderMode, filtering, excludedCount) {
  return folderMode && !filtering ? excludedCount : 0;
}
