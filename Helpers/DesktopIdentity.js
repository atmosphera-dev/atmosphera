.pragma library

// One identity for an application, whichever name it arrived under: a Wayland
// app ID, a StartupWMClass alias or a desktop file name. Models, labels and
// actions all compare applications here.

function stripSuffix(appId) {
  if (typeof appId !== "string")
    return "";
  const id = appId.trim();
  return /\.desktop$/i.test(id) ? id.slice(0, -8) : id;
}

function normalize(appId) {
  return stripSuffix(appId).toLowerCase();
}

// Desktop entry for an ID or alias, or null. `entries` is DesktopEntries.
function lookup(appId, entries) {
  const id = stripSuffix(appId);
  if (!id || !entries)
    return null;
  try {
    return entries.heuristicLookup(id) || entries.byId(id) || null;
  } catch (e) {
    return null;
  }
}

// Desktop file name for an ID or alias; the given ID when no entry matches.
function resolve(appId, entries) {
  return lookup(appId, entries)?.id || appId;
}

function displayName(appId, entries) {
  return lookup(appId, entries)?.name || appId;
}

// resolve() that looks each ID up once. Entries can change, so make a new one
// for each piece of work instead of keeping it.
function resolver(entries) {
  const known = new Map();
  return function (appId) {
    if (!known.has(appId))
      known.set(appId, resolve(appId, entries));
    return known.get(appId);
  };
}

function sameApp(a, b, resolveId) {
  const first = normalize(a), second = normalize(b);
  if (!first || !second)
    return false;
  return first === second || normalize(resolveId(a)) === normalize(resolveId(b));
}

// The stored pin an application matches, or "". An exact name wins over an alias.
function findPin(pins, appId, resolveId) {
  const list = Array.from(pins || []), id = normalize(appId);
  if (!id)
    return "";
  return list.find(pin => normalize(pin) === id) || list.find(pin => sameApp(pin, appId, resolveId)) || "";
}

function isPinned(pins, appId, resolveId) {
  return findPin(pins, appId, resolveId) !== "";
}

// Pins without the application, whichever name they have it under.
function removePin(pins, appId, resolveId) {
  return Array.from(pins || []).filter(pin => !sameApp(pin, appId, resolveId));
}

// Pins with the application before the one that is at `index` now. A pin it
// already has moves there and keeps its name.
function keepAt(pins, appId, index, resolveId) {
  const list = Array.from(pins || []);
  if (!normalize(appId))
    return list;
  const pin = findPin(list, appId, resolveId) || resolveId(appId);
  return [...removePin(list.slice(0, index), appId, resolveId), pin, ...removePin(list.slice(index), appId, resolveId)];
}

// Pins after the user's Pin or Unpin. It unpins exactly when isPinned() is true.
function togglePin(pins, appId, resolveId) {
  const list = Array.from(pins || []);
  return isPinned(list, appId, resolveId) ? removePin(list, appId, resolveId) : keepAt(list, appId, list.length, resolveId);
}

// Pins in the order their rows are shown, then the pins without a row.
function orderPins(pins, rows, resolveId) {
  const list = Array.from(pins || []), ordered = [];
  const add = pin => {
    if (pin && !ordered.includes(pin))
      ordered.push(pin);
  };
  rows.forEach(row => add(findPin(list, row.appId, resolveId)));
  list.forEach(add);
  return ordered;
}
