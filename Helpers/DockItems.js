.pragma library
.import "DesktopIdentity.js" as DesktopIdentity

// The items a dock keeps, in order: apps by their desktop file name, and separators
// as "separator:N". No desktop file name has a colon.

function isSeparator(item) {
  return typeof item === "string" && /^separator:[1-9]\d*$/.test(item);
}

// Only the apps.
function apps(items) {
  return Array.from(items || []).filter(item => !isSeparator(item));
}

// A separator is itself under no other name, so no app is ever looked up for it.
function identities(resolveId) {
  return name => isSeparator(name) ? name : resolveId(name);
}

// The stored name of an app or a separator, or "".
function find(items, name, resolveId) {
  return DesktopIdentity.findPin(items, name, identities(resolveId));
}

// The kept app a window belongs to, or "".
function findApp(items, appId, resolveId) {
  return DesktopIdentity.findPin(apps(items), appId, resolveId);
}

// Keeps an app or a separator before another item, or after the last one.
function keepBefore(items, name, before, resolveId) {
  const list = Array.from(items || []), place = list.indexOf(before);
  return DesktopIdentity.keepAt(list, name, place < 0 ? list.length : place, identities(resolveId));
}

// Puts an app or a separator at a place, counted from 0; past the end is the end.
function placeAt(items, name, index, resolveId) {
  return keepBefore(items, name, remove(items, name, resolveId)[index], resolveId);
}

function remove(items, name, resolveId) {
  return DesktopIdentity.removePin(items, name, identities(resolveId));
}

// Keeps an app after the last item. One that is there already stays where it is.
function keepApp(items, appId, resolveId) {
  return findApp(items, appId, resolveId) ? Array.from(items) : keepBefore(items, appId, "", resolveId);
}

// Adds a separator right after an item, and nothing after one that isn't there.
function addSeparatorAfter(items, name, resolveId) {
  const list = Array.from(items || []), after = find(list, name, resolveId);
  return after ? keepBefore(list, newSeparator(list), list[list.indexOf(after) + 1] ?? "", resolveId) : list;
}

// The name of a separator that isn't there yet, with the lowest free number.
function newSeparator(items) {
  let number = 1;
  while (Array.from(items || []).includes("separator:" + number))
    number++;
  return "separator:" + number;
}

// The place, counted from 0, that a position counted from 1 names, or -1 for anything
// else. Past the end of `count` items is the end.
function parsePosition(text, count) {
  return /^[1-9]\d*$/.test(text) ? Math.min(Number(text) - 1, count) : -1;
}

// The items in the order of these rows, which show separators too.
function arranged(items, rows, resolveId) {
  return DesktopIdentity.orderPins(items, rows, identities(resolveId));
}

// The same for rows that show only apps: every separator stays where it is.
function arrangedApps(items, rows, resolveId) {
  const ordered = DesktopIdentity.orderPins(apps(items), rows, resolveId);
  return Array.from(items || []).map(item => isSeparator(item) ? item : ordered.shift()).filter(item => item !== undefined);
}
