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

function presentationFor(api, item) {
  for (let host = item; host; host = host.parent) {
    if (host._pluginPresentation)
      return host._pluginPresentation.accepts(api, item) ? host._pluginPresentation : null;
  }
  return null;
}

function showContextMenu(api, item, itemsOrBuilder, onTriggered, options) {
  return presentationFor(api, item)?.showMenu(item, itemsOrBuilder, onTriggered, options) ?? false;
}

function openSettings(api, item, options) {
  return presentationFor(api, item)?.openSettings(item, options) ?? false;
}

function tooltipDirection(edge) {
  switch (edge) {
  case "left": return "right";
  case "right": return "left";
  case "bottom": return "top";
  default: return "bottom";
  }
}
