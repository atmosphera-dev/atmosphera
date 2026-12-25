.pragma library

// The window one step from the focused one, in the order the taskbar shows
// them. Rows without a window are pinned apps and take no step. With no focused
// row the step starts at the first window.
function nextWindow(rows, direction) {
  const windows = rows.filter(row => row.window).map(row => row.window);
  if (!windows.length)
    return null;
  const current = Math.max(0, windows.findIndex(window => window.isFocused));
  return windows[(current + direction + windows.length) % windows.length];
}
