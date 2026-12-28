.pragma library
.import "DesktopIdentity.js" as DesktopIdentity

// Rows of one dock on one output. A row has a type ("pinned", "running" or
// "pinned-running"), an appId, a title and the windows it stands for. The appId
// of a pinned row is the stored pin.

// Whether this dock shows the window.
function showsWindow(toplevel, onlySameOutput, screen) {
  return !!toplevel && (!onlySameOutput || !toplevel.screens || toplevel.screens.includes(screen));
}

// `windows` are the windows this dock shows. A pin without one of them gets a
// launcher row, even when the app runs on another output.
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
      const pin = DesktopIdentity.findPin(pins, toplevel.appId, resolveId);
      addWindow(pin ? "pinned-running" : "running", pin || toplevel.appId, toplevel);
    }
  }

  function addPins() {
    for (const pin of pins) {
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
  for (const key of order) {
    for (let i = 0; i < remaining.length; ) {
      if (rowKey(remaining[i], grouped) === key)
        sorted.push(remaining.splice(i, 1)[0]);
      else
        i++;
    }
  }
  return sorted.concat(remaining);
}

// With pinnedStatic the kept apps come first, in the order of their pins.
function orderSections(rows, pins, pinnedStatic) {
  if (!pinnedStatic)
    return rows;
  const kept = rows.filter(row => row.type !== "running").sort((a, b) => pins.indexOf(a.appId) - pins.indexOf(b.appId));
  return kept.concat(rows.filter(row => row.type === "running"));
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

function itemCount(rows, showLauncher) {
  return rows.length + (showLauncher ? 1 : 0);
}
