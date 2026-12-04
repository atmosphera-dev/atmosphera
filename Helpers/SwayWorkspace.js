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
