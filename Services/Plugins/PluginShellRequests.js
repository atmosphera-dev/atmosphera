.pragma library

function panelName(destination) {
  switch (destination) {
  case "battery": return "batteryPanel";
  case "sessionMenu": return "sessionMenuPanel";
  case "controlCenter": return "controlCenterPanel";
  default: return null;
  }
}

function panelRequest(destination, options) {
  const action = options?.action;
  if (!(destination === "battery" && action === "toggle"
        || destination === "sessionMenu" && (action === "open" || action === "toggle")
        || destination === "controlCenter" && action === "close"))
    return null;
  return { action, anchor: options.anchor };
}

function launcherRequest(options, ownQuery) {
  const action = options?.action;
  if (action !== "open" && action !== "toggle" && action !== "close")
    return null;
  let query = options.query;
  const matchPrefix = options.matchPrefix;
  if (query?.provider === "self") {
    query = ownQuery?.();
    if (typeof query !== "string")
      return null;
  }
  if (query !== undefined && (typeof query !== "string" || action === "close"))
    return null;
  if (matchPrefix !== undefined && (action !== "toggle" || typeof matchPrefix !== "string" || !matchPrefix.length))
    return null;
  return { action, query, matchPrefix };
}

function launcherTransition(request, open, currentQuery) {
  if (request.action === "close")
    return open ? "close" : "refuse";
  if (!open)
    return "open";
  if (request.action === "toggle" && (!request.matchPrefix || currentQuery.startsWith(request.matchPrefix)))
    return "close";
  return "reuse";
}

function canRequestProfileThemeReload(mainEntry, canAdmit, reload, callback) {
  return !!mainEntry && typeof reload === "function" && typeof callback === "function" && canAdmit();
}

function requestProfileThemeReload(mainEntry, canAdmit, reload, callback, isCurrent) {
  if (!canRequestProfileThemeReload(mainEntry, canAdmit, reload, callback))
    return false;

  let pending = true;
  function complete(receipt) {
    if (!pending)
      return;
    pending = false;
    if (isCurrent())
      callback(receipt);
  }

  reload(complete);
  return true;
}
