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

function containsVisibleItem(view, item) {
  if (!item?.visible)
    return false;
  for (let candidate = item; candidate; candidate = candidate.parent) {
    if (candidate === view)
      return true;
  }
  return false;
}

function feedbackFor(api, item, detached = null) {
  if (!api)
    return null;
  for (let host = item; host; host = host.parent) {
    const presentation = host._pluginPresentation;
    const feedback = host._pluginViewFeedback ?? presentation?.feedback;
    if (feedback || presentation)
      return feedback?.accepts(api, item) ? feedback : null;
  }
  return detached;
}

function showToast(api, item, request, detached = null) {
  return feedbackFor(api, item, detached)?.showToast(item, request) ?? false;
}

function showTooltip(api, item, content, options, detached = null) {
  return feedbackFor(api, item, detached)?.showTooltip(item, content, options) ?? false;
}

function updateTooltip(api, item, content, anchor, detached = null) {
  return feedbackFor(api, item, detached)?.updateTooltip(item, content, anchor) ?? false;
}

function hideTooltip(api, item, anchor, options, detached = null) {
  return feedbackFor(api, item, detached)?.hideTooltip(item, anchor, options) ?? false;
}

function tooltipDirection(edge) {
  switch (edge) {
  case "left": return "right";
  case "right": return "left";
  case "bottom": return "top";
  default: return "bottom";
  }
}
