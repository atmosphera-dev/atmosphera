.pragma library
.import "DesktopIdentity.js" as DesktopIdentity
.import "DockItems.js" as DockItems

// Whether a dock with this display mode hides. With any other one it keeps its row
// free of windows.
function hides(displayMode) {
  return displayMode === "auto_hide";
}

// Rows of one dock on one output. A row has a type ("pinned", "running",
// "pinned-running" or "separator"), an appId, a title and the windows it stands
// for. The appId of a kept row is the stored item, also for a separator.

// Whether this dock shows the window.
function showsWindow(toplevel, onlySameOutput, screen) {
  return !!toplevel && (!onlySameOutput || !toplevel.screens || toplevel.screens.includes(screen));
}

// `windows` are the windows this dock shows, `pins` the kept items. An app without
// one of them gets a launcher row, even when it runs on another output.
function buildRows(windows, pins, pinnedStatic, resolveId, nameFor) {
  const rows = [], placed = new Set(), launchers = new Set();

  function addWindow(type, appId, toplevel) {
    if (placed.has(toplevel))
      return;
    placed.add(toplevel);
    rows.push({type: type, appId: appId, title: toplevel.title, toplevel: toplevel, toplevels: [toplevel]});
  }

  function addWindows() {
    for (const toplevel of windows) {
      const pin = DockItems.findApp(pins, toplevel.appId, resolveId);
      addWindow(pin ? "pinned-running" : "running", pin || toplevel.appId, toplevel);
    }
  }

  function addSeparator(name) {
    if (!launchers.has(name))
      rows.push({type: "separator", appId: name, title: "", toplevel: null, toplevels: []});
    launchers.add(name);
  }

  function addPins() {
    for (const pin of pins) {
      if (DockItems.isSeparator(pin)) {
        addSeparator(pin);
        continue;
      }
      const running = windows.filter(toplevel => DesktopIdentity.sameApp(toplevel.appId, pin, resolveId));
      running.forEach(toplevel => addWindow("pinned-running", pin, toplevel));
      if (running.length || launchers.has(pin))
        continue;
      launchers.add(pin);
      rows.push({type: "pinned", appId: pin, title: nameFor(pin) || pin, toplevel: null, toplevels: []});
    }
  }

  if (pinnedStatic) {
    addPins();
    addWindows();
  } else {
    addWindows();
    addPins();
  }
  return rows;
}

// Open windows in the order they were last used, the latest first.
function noteActive(recency, toplevel, open) {
  const earlier = (recency || []).filter(other => other !== toplevel && open.includes(other));
  return toplevel ? [toplevel].concat(earlier) : earlier;
}

// The window used last, or the first one when none was used yet.
function recentWindow(toplevels, recency) {
  return (recency || []).find(toplevel => toplevels.includes(toplevel)) || toplevels[0] || null;
}

// What a click on the app shows: its last used window, or the one after the
// active window when the app is already in front.
function nextWindow(toplevels, active, recency) {
  const current = toplevels.indexOf(active);
  return current < 0 ? recentWindow(toplevels, recency) : toplevels[(current + 1) % toplevels.length];
}

// A number for each open window. It is never given to another window.
function numberWindows(numbers, open) {
  const next = {last: numbers?.last || 0, byWindow: new Map()};
  for (const toplevel of open)
    next.byWindow.set(toplevel, numbers?.byWindow.get(toplevel) || ++next.last);
  return next;
}

// Names a row within one dock for as long as the app or window is shown.
function rowId(row, grouped, windowId) {
  if (row.type === "separator")
    return row.appId;
  return grouped || !row.toplevel ? "app:" + row.appId : "window:" + windowId(row.toplevel);
}

// One row per app, holding all of its windows.
function groupRows(rows, recency) {
  const groups = new Map();
  for (const row of rows) {
    const pinned = row.type !== "running";
    const group = groups.get(row.appId);
    if (group) {
      group.toplevels.push(...row.toplevels.filter(toplevel => !group.toplevels.includes(toplevel)));
      group.isPinned = group.isPinned || pinned;
    } else {
      groups.set(row.appId, {type: row.type, appId: row.appId, title: row.title, toplevels: row.toplevels.slice(), isPinned: pinned});
    }
  }
  return Array.from(groups.values(), group => {
    group.toplevel = recentWindow(group.toplevels, recency);
    if (group.type === "separator")
      return group;
    group.type = !group.toplevels.length ? "pinned" : group.isPinned ? "pinned-running" : "running";
    if (group.toplevel?.title?.trim())
      group.title = group.toplevel.title;
    return group;
  });
}

// What keeps a row in its place between updates. Pins and groups keep their
// slot by app; separate windows of an unpinned app are told apart.
function rowKey(row, grouped) {
  if (!row)
    return null;
  return grouped || row.type !== "running" ? row.appId : row.toplevel || row.appId;
}

function sortRows(rows, order, grouped) {
  if (!order || !order.length)
    return rows;
  const remaining = rows.slice(), sorted = [];
  for (const known of order) {
    // An app that is kept while it runs goes by its item from then on, and stays there
    const kept = remaining.find(row => row.type !== "running" && row.toplevel && (row.toplevel === known || row.toplevel.appId === known));
    const key = kept ? kept.appId : known;
    for (let i = 0; i < remaining.length; ) {
      if (rowKey(remaining[i], grouped) === key)
        sorted.push(remaining.splice(i, 1)[0]);
      else
        i++;
    }
  }
  return sorted.concat(remaining);
}

// The kept rows in the order of their items. Several windows of one app keep theirs,
// which QML's sort() doesn't promise.
function keptRows(rows, items) {
  return [].concat(...Array.from(new Set(items), item => rows.filter(row => row.type !== "running" && row.appId === item)));
}

// Puts the rows of a kept item right after those of the item before it, or first.
function placeAfterPrevious(rows, items, item) {
  const isOf = (row, name) => row.type !== "running" && row.appId === name;
  const previous = items[items.indexOf(item) - 1], others = rows.filter(row => !isOf(row, item));
  const place = others.reduce((after, row, index) => isOf(row, previous) ? index + 1 : after, 0);
  return others.slice(0, place).concat(rows.filter(row => isOf(row, item)), others.slice(place));
}

// Puts each separator the order doesn't know yet right after the item before it.
function placeSeparators(rows, items, order) {
  return rows.filter(row => row.type === "separator" && !(order || []).includes(row.appId)).reduce((placed, row) => placeAfterPrevious(placed, items, row.appId), rows);
}

// Without pinnedStatic the kept rows have places among the others, and follow their
// items when those change. `known` are the items these rows were built from the last
// time. A new item that has a known one after it was put at that place, and shows
// between its neighbours. Any other one was only added at the end: that leaves a
// running app where it is. Where items were put in another order, or the rows beside a
// new one contradict its place, the kept rows' places get them in their items' order.
function followItems(rows, known, items) {
  const common = list => list.filter(item => known.includes(item) && items.includes(item));
  let placed = rows, agrees = JSON.stringify(common(known)) === JSON.stringify(common(items));
  items.forEach((item, index) => {
    const next = known.includes(item) ? undefined : items.slice(index + 1).find(other => known.includes(other));
    if (next === undefined)
      return;
    placed = placeAfterPrevious(placed, items, item);
    const placeOf = name => placed.findIndex(row => row.type !== "running" && row.appId === name);
    agrees = agrees && placeOf(item) < placeOf(next);
  });
  if (agrees)
    return placed;
  const kept = keptRows(placed, items);
  return placed.map(row => row.type === "running" ? row : kept.shift());
}

// With pinnedStatic the kept items come first, in their stored order.
function orderSections(rows, pins, pinnedStatic) {
  if (!pinnedStatic)
    return rows;
  return keptRows(rows, pins).concat(rows.filter(row => row.type === "running"));
}

// Known keys that are still shown keep their order; new ones go to the end.
function reconcileOrder(order, rows, grouped) {
  const keys = new Set(rows.map(row => rowKey(row, grouped)));
  return Array.from(new Set((order || []).filter(key => keys.has(key)).concat(Array.from(keys))));
}

function moveRow(rows, from, to) {
  if (from === to || from < 0 || to < 0 || from >= rows.length || to >= rows.length)
    return rows;
  const moved = rows.slice();
  moved.splice(to, 0, moved.splice(from, 1)[0]);
  return moved;
}

// What the dock draws, in order. The divider stands only between kept items and
// other running apps, which are apart only with pinnedStatic. Right after a
// separator it is "closed": it takes no room, but its place is still one to drop at.
function entries(rows, options) {
  const list = rows.map(row => ({id: row.id, kind: row.type === "separator" ? "separator" : "app", row: row}));
  const others = options.pinnedStatic ? rows.findIndex(row => row.type === "running") : -1;
  if (others > 0)
    list.splice(others, 0, {id: "divider", kind: list[others - 1].kind === "separator" ? "closed" : "divider", row: null});
  if (options.showLauncher)
    list.splice(options.launcherPosition === "start" ? 0 : list.length, 0, {id: "launcher", kind: "launcher", row: null});
  return list;
}

function isDivider(entry) {
  return entry?.id === "divider";
}

// Whether the user can drag the entry: an app or a separator.
function isMovable(entry) {
  return entry?.kind === "app" || entry?.kind === "separator";
}

// The slots an entry can be dragged to: its own group, and for a running app also
// the kept ones before the divider, up to the divider's own slot.
function dragRange(list, index) {
  let first = index, last = index;
  while (isMovable(list[first - 1]))
    first--;
  while (isMovable(list[last + 1]))
    last++;
  if (isDivider(list[first - 1]))
    first = dragRange(list, first - 2).first;
  return {first: first, last: last};
}

// What releasing the entry from slot `from` at slot `to` does: "move", "keep",
// "remove" or "" for nothing. `away` is a release away from the dock.
function dropAction(list, from, to, away) {
  const row = list[from]?.row;
  if (!row)
    return "";
  if (away)
    return row.type === "running" ? "" : "remove";
  if (to < 0 || to === from)
    return "";
  const divider = list.findIndex(isDivider);
  return to <= divider && divider < from ? "keep" : "move";
}

// The entries as {id, kind}, the way that release would leave them. The kind is
// "closed" for an entry being removed and for a divider without apps on both sides.
// With `keepGap` the entry being removed has its gap until the release, for a dock
// that can't show it anywhere else.
function dragPreview(list, from, to, action, keepGap) {
  const closing = action === "remove" && !keepGap;
  const moved = action === "" || closing ? list : moveRow(list, from, to);
  const row = moved.map(entry => ({id: entry.id, kind: closing && entry === list[from] ? "closed" : isDivider(entry) ? "divider" : entry.kind}));
  const open = row.filter(entry => entry.kind !== "closed");
  const divider = open.findIndex(isDivider);
  if (divider >= 0 && (open[divider - 1]?.kind !== "app" || open[divider + 1]?.kind !== "app"))
    open[divider].kind = "closed";
  return row;
}

// What a menu offers, in order. Each item says what it `does`; "show" comes with
// the window to show and "shortcut" with the app's own action.

// The menu of an app with these open windows. Several windows of a grouped app are
// listed first, and with the "list" style there is nothing else.
function appMenu(windows, options) {
  const listed = options.grouped && windows.length > 1;
  const items = listed ? windows.map(toplevel => ({does: "show", window: toplevel})) : [];
  if (listed && options.style === "list")
    return items;
  if (listed)
    items.push({does: "separator"});
  if (windows.length)
    items.push({does: "focus"});
  items.push({does: options.kept ? "remove" : "keep"});
  if (options.kept)
    items.push({does: "add-separator"});
  if (windows.length)
    items.push({does: listed ? "close-all" : "close"});
  return items.concat((options.shortcuts || []).map(shortcut => ({does: "shortcut", shortcut: shortcut})));
}

// The dock's own menu. The attached dock neither hides by a mode nor magnifies.
function dockMenu(dock) {
  const items = dock.dockType === "attached" ? [] : [hides(dock.displayMode) ? "hiding-off" : "hiding-on", dock.magnification ? "magnification-off" : "magnification-on"];
  return items.concat("dock-settings").map(does => ({does: does}));
}

// The menu of a separator goes on with the dock's own.
function separatorMenu(dock) {
  return [{does: "remove-separator"}].concat(dockMenu(dock));
}

// Starting apps are {appId, windows}: how many windows the app had, on every
// output, when it was started. One more than that ends the start; one that closes
// meanwhile doesn't hide the new one. `countWindows` answers for an app ID.
function stillStarting(starting, countWindows) {
  return starting.map(app => ({appId: app.appId, windows: app.windows, now: countWindows(app.appId)})).filter(app => app.now <= app.windows).map(app => ({appId: app.appId, windows: app.now}));
}

// The title of the window a row stands for, or the app's name while there is none.
function windowTitle(row, recency) {
  const title = recentWindow(row.toplevels, recency)?.title?.trim();
  return title && title !== "Loading..." ? title : row.name || row.appId;
}

// Which running mark an app gets: "single", "dots", "number" or "" for none.
// `showInactive` marks every running app instead of only the active one.
function indicatorStyle(windowCount, active, groupStyle, showInactive) {
  if (windowCount > 1 && groupStyle !== "single")
    return groupStyle === "dots" ? "dots" : "number";
  return active || (showInactive && windowCount > 0) ? "single" : "";
}

// The dots shown for `count` windows: at most `limit`, around the focused one.
function visibleDots(count, focused, limit) {
  const shown = Math.min(count, limit);
  const first = Math.max(0, Math.min(count - shown, Math.max(0, focused) - Math.floor(limit / 2)));
  return {first: first, count: shown, before: first > 0, after: first + shown < count};
}

// The bar's own launcher button on this output, as {section, index, settings}.
function launcherWidget(widgetsBySection) {
  for (const section of ["left", "center", "right"]) {
    const widgets = Array.from(widgetsBySection?.[section] || []);
    const index = widgets.findIndex(widget => widget?.id === "Launcher");
    if (index >= 0)
      return {section: section, index: index, settings: widgets[index]};
  }
  return {section: "", index: -1, settings: {}};
}

// The dock's launcher picture. Without an icon of its own it is Atmosphera's logo.
function launcherLook(dock) {
  return {icon: dock.launcherIcon || "", color: dock.launcherIconColor || "none", distroLogo: !!dock.launcherUseDistroLogo};
}
