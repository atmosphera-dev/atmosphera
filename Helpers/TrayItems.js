.pragma library

// Which tray items a Tray widget shows, and where. The bar and the drawer both
// use project(), so an item is in one of them or in neither.

const passive = 0; // SystemTray.Passive

function title(item) {
  return item?.tooltipTitle || item?.name || item?.id || "";
}

// Whole-name match, ignoring case. Only "*" is special in a rule.
function matchesRule(name, rule) {
  if (!name || !rule || typeof rule !== "string")
    return false;
  const pattern = rule.split("*").map(part => part.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join(".*");
  return new RegExp("^" + pattern + "$", "i").test(name);
}

function matchesAny(item, rules) {
  const name = title(item);
  return Array.from(rules || []).some(rule => matchesRule(name, rule));
}

// What one placed widget asks for, with the widget defaults filled in.
function policy(settings, metadata) {
  return {
    blacklist: settings?.blacklist || metadata?.blacklist || [],
    pinned: settings?.pinned || metadata?.pinned || [],
    drawerEnabled: settings?.drawerEnabled ?? metadata?.drawerEnabled ?? true,
    hidePassive: settings?.hidePassive ?? metadata?.hidePassive ?? true,
    colorizeIcons: settings?.colorizeIcons ?? metadata?.colorizeIcons ?? false
  };
}

function isEligible(item, rules) {
  return !!item && !(rules.hidePassive && item.status === passive) && !matchesAny(item, rules.blacklist);
}

function project(items, rules) {
  const shown = Array.from(items || []).filter(item => isEligible(item, rules));
  if (!rules.drawerEnabled)
    return {inline: shown, drawer: []};
  return {
    inline: shown.filter(item => matchesAny(item, rules.pinned)),
    drawer: shown.filter(item => !matchesAny(item, rules.pinned))
  };
}

// Everything project() reads from the items. A binding on this follows changes
// to items that are already registered, hidden ones included.
function signature(items) {
  return JSON.stringify(Array.from(items || [], item => [item?.status, title(item)]));
}

function sameItems(a, b) {
  return a.length === b.length && a.every((item, i) => item === b[i]);
}

// Primary click: an item that is only a menu has nothing to activate.
function primaryAction(item) {
  return item.onlyMenu ? "menu" : "activate";
}

// Forward a wheel step as the pointer reported it, one call per axis.
function scroll(item, angleDelta) {
  if (angleDelta.y)
    item.scroll(angleDelta.y, false);
  if (angleDelta.x)
    item.scroll(angleDelta.x, true);
}
