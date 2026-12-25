.pragma library

// hideWhenIdle is the setting that "idle" replaced. A saved true still means idle.
function effectiveHideMode(hideMode, hideWhenIdle) {
  return hideWhenIdle ? "idle" : hideMode;
}

// Choosing a mode also clears the old flag, which would otherwise override it.
function hideModeChoice(mode) {
  return {hideMode: mode, hideWhenIdle: false};
}
