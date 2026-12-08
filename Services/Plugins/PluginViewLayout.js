.pragma library
.import "PluginShellRequests.js" as Requests

function panelPreferredDimension(item, property) {
  const value = item?.[property];
  return value > 0 ? value : undefined;
}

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

function openSettingsWithoutItem(api, options, findPanel, openOnCurrentScreen) {
  function current() {
    return !!api && api._feedbackCurrent() && api.settingsContext?.current();
  }

  if (options?.closeSource !== true || !current() || !api.manifest?.entryPoints?.settings)
    return false;
  const source = findPanel(api);
  return source ? source.openSettings(source.view, options, current) : openOnCurrentScreen(api, current);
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

function shellRequestsFor(api, item, detached) {
  if (!api || !item?.visible)
    return null;
  for (let host = item; host; host = host.parent) {
    const requests = host._pluginShellRequests ?? host._pluginPresentation;
    if (requests || host._pluginViewFeedback || host._pluginViewLayout)
      return (requests?.acceptsShellRequest?.(api, item) ?? requests?.accepts?.(api, item)) ? requests : null;
  }
  return detached;
}

function requestShellPanel(api, item, destination, options, detached = null) {
  const request = Requests.panelRequest(destination, options);
  return !!request && shellRequestsFor(api, item, detached)?.requestShellPanel?.(item, destination, request) === true;
}

function isShellPanelOpen(api, item, destination, detached = null) {
  return !!Requests.panelName(destination) && shellRequestsFor(api, item, detached)?.isShellPanelOpen?.(item, destination) === true;
}

function requestLauncher(api, item, options, onClosed, detached = null) {
  const host = shellRequestsFor(api, item, detached);
  const request = Requests.launcherRequest(options, api?._ownLauncherQuery);
  return !!request && (onClosed === undefined || typeof onClosed === "function") && host?.requestLauncher?.(item, request, onClosed) === true;
}

function prepareCapture(api, item, callback, detached = null) {
  return typeof callback === "function" && shellRequestsFor(api, item, detached)?.prepareCapture?.(item, callback) === true;
}

function requestCalendarMonth(api, item, options, callback) {
  const host = shellRequestsFor(api, item, null);
  if (!host || typeof callback !== "function")
    return false;
  const view = host.view, screen = host.screen, key = host.placementKey;
  function currentOrigin() {
    return !!host && host.view === view && host.screen === screen && host.placementKey === key && shellRequestsFor(api, item, null) === host;
  }
  return host.requestCalendarMonth?.(item, options, callback, currentOrigin) === true;
}

function tooltipDirection(edge) {
  switch (edge) {
  case "left": return "right";
  case "right": return "left";
  case "bottom": return "top";
  default: return "bottom";
  }
}
