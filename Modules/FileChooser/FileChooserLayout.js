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

// An unset position starts centered. Requested positions are request-local;
// screen, scale and size changes all re-evaluate this same projection.
function keepOnScreen(position, size, output) {
  var x = Number.isFinite(position.x) ? position.x : (output.width - size.width) / 2;
  var y = Number.isFinite(position.y) ? position.y : (output.height - size.height) / 2;
  return {
    x: Math.max(0, Math.min(x, output.width - size.width)),
    y: Math.max(0, Math.min(y, output.height - size.height))
  };
}

// Output fitting is a projection, not a settings write. Even the narrow
// minimum gives way when the output is smaller; the saved preference survives.
function fitPanelExtent(preferred, minimum, output, inset) {
  return Math.min(Math.max(0, output - inset), Math.max(minimum, preferred));
}

// Coordinates belong to the popup's parent. Bounds may start above/left of
// that parent (footer, a breadcrumb, or a nested combobox in the View popup).
function boundPopup(position, size, bounds, control, above) {
  var width = Math.max(0, Math.min(size.width, bounds.width));
  var height = Math.max(0, Math.min(size.height, bounds.height));
  var y = Math.max(bounds.y, Math.min(position.y, bounds.y + bounds.height - height));
  if (control) {
    var top = Math.max(bounds.y, Math.min(control.y, bounds.y + bounds.height));
    var bottom = Math.max(bounds.y, Math.min(control.y + control.height, bounds.y + bounds.height));
    var before = top - bounds.y, after = bounds.y + bounds.height - bottom;
    // Keep the anchor usable: prefer its requested side, then the other side,
    // then the larger space. Never slide a control's list over the control.
    var useAbove = above ? (height <= before || (height > after && before >= after))
                         : (height > after && (height <= before || before > after));
    height = Math.min(height, useAbove ? before : after);
    y = useAbove ? top - height : bottom;
  }
  return {
    x: Math.max(bounds.x, Math.min(position.x, bounds.x + bounds.width - width)),
    y: y,
    width: width,
    height: height
  };
}

// Measure the wide contract, never the layout selected by the answer.
function narrowLayout(available, sidebarMinimum, listingMinimum) {
  return available < sidebarMinimum + listingMinimum;
}

function rowMinimum(widths, gap) {
  var shown = widths.filter(width => width > 0);
  return shown.reduce((total, width) => total + width, 0) + Math.max(0, shown.length - 1) * gap;
}

function filterFieldVisible(narrow, expanded, text, locationEditing) {
  return !narrow || (!locationEditing && (expanded || text.length > 0));
}
