.pragma library

function row(ws) {
  if (!ws || ws.id < 1)
    return null;
  const name = ws.name || "";
  return {
    id: ws.id,
    // IPC IDs identify live nodes, not a wallpaper choice across workspace lifetimes.
    routeId: name,
    idx: ws.num,
    name: name,
    output: (ws.monitor && ws.monitor.name) ? ws.monitor.name : "",
    isActive: ws.active === true,
    isFocused: ws.focused === true,
    isUrgent: ws.urgent === true,
    isOccupied: true,
    handle: ws
  };
}

function windowKey(appId, title) {
  return JSON.stringify([appId || "", title || ""]);
}

// Count the windows below each workspace node of a get_tree reply, by app and
// title. Workspaces are keyed by node id: every workspace without a leading
// number in its name has the same num, -1.
function countWindows(tree) {
  const counts = new Map();
  function visit(node, workspaceId) {
    if (!node)
      return;
    if (node.type === "workspace")
      workspaceId = node.id;
    const appId = node.app_id || node.window_properties?.class;
    if ((node.type === "con" || node.type === "floating_con") && appId && workspaceId !== null) {
      if (!counts.has(workspaceId))
        counts.set(workspaceId, new Map());
      const windows = counts.get(workspaceId);
      const key = windowKey(appId, node.name);
      windows.set(key, (windows.get(key) ?? 0) + 1);
    }
    for (const child of (node.nodes ?? []).concat(node.floating_nodes ?? []))
      visit(child, workspaceId);
  }
  visit(tree, null);
  return counts;
}

// Hand out workspaces to toplevels, which carry no sway id: each counted
// window is given once, to the first listed workspace that still has one.
// Returns (appId, title) => workspace id, or -1 when none is known.
function windowPlacer(counts, workspaceIds) {
  const used = new Map();
  return (appId, title) => {
    const key = windowKey(appId, title);
    for (const id of workspaceIds) {
      const slot = JSON.stringify([id, key]);
      const taken = used.get(slot) ?? 0;
      if (taken < (counts.get(id)?.get(key) ?? 0)) {
        used.set(slot, taken + 1);
        return id;
      }
    }
    return -1;
  };
}
