.pragma library

function layoutFor(item) {
  // The marker lives on the visual host, not in the placement cache. It is
  // available during Loader incubation and goes away with the host.
  for (let host = item; host; host = host.parent) {
    if (host._pluginViewLayout)
      return host._pluginViewLayout;
  }
  return null;
}

function tooltipDirection(edge) {
  switch (edge) {
  case "left": return "right";
  case "right": return "left";
  case "bottom": return "top";
  default: return "bottom";
  }
}
