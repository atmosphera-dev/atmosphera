.pragma library

// Where a mangowc client is shown: its own monitor and one of its own tags.
// `remembered` is the window's previous placement and only fills in what the
// client does not say. `monitors` maps monitor names to their last payload.
// Returns {output, tag}, either null when unknown.
function placement(client, monitors, remembered) {
  const output = client.monitor || remembered?.output || null;
  const tags = Array.from(client.tags ?? []);
  const active = client.is_focused ? Array.from(monitors[client.monitor]?.tags ?? []).filter(tag => tag.is_active).map(tag => tag.index) : [];
  // A window can carry several tags. Show it on the one in view while it has
  // the focus, then where it was last shown, as long as it still has that tag.
  const choices = active.concat(remembered?.tag ?? []);
  const tag = tags.length ? choices.find(index => tags.includes(index)) ?? tags[0] : choices[0] ?? null;
  return {
    output,
    tag
  };
}

// mangowc looks for a monitor argument anywhere in the names: DP-1 alone also
// means eDP-1. This matches one name only.
function monitorPattern(name) {
  return "^" + String(name).replace(/[^A-Za-z0-9_-]/g, "\\$&") + "$";
}

// The entries of a map whose keys are still in use.
function retained(map, keys) {
  const kept = {};
  for (const key of keys) {
    if (key in map)
      kept[key] = map[key];
  }
  return kept;
}
