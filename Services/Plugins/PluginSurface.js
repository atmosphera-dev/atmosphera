.pragma library

function isVisualEntry(entryPoint) {
  return ["barWidget", "panel", "desktopWidget", "controlCenterWidget"].includes(entryPoint);
}

function isRevisionId(id) {
  return typeof id === "string" || (typeof id === "number" && Number.isFinite(id));
}

function relativeEntry(manifest, entryPoint) {
  const entries = manifest?.entryPoints;
  return entries && Object.prototype.hasOwnProperty.call(entries, entryPoint) && typeof entries[entryPoint] === "string" ? entries[entryPoint] : "";
}

function validPaths(root, entry) {
  return typeof root === "string" && root.startsWith("/") && !root.includes("\0") &&
    !root.split("/").some(part => part === "." || part === "..") &&
    typeof entry === "string" && !entry.includes("\0") && !entry.includes("\\") &&
    entry.split("/").every(part => part && part !== "." && part !== "..");
}

function entryUrl(root, entry) {
  return "file://" + (root.replace(/\/+$/, "") + "/" + entry).split("/").map(encodeURIComponent).join("/");
}

function valueCopy(value) {
  return value == null ? value : JSON.parse(JSON.stringify(value));
}

function previewContext(entryPoint, context, width, height) {
  const values = Object.assign({}, context);
  if (entryPoint === "panel" && values.panelWorkArea === undefined)
    values.panelWorkArea = Qt.rect(0, 0, width, height);
  for (const key of ["widgetData", "widgetSettings"]) {
    if (key in values)
      values[key] = valueCopy(values[key]);
  }
  return values;
}

function isIslandItem(item) {
  for (let ancestor = item; ancestor; ancestor = ancestor.parent) {
    if (ancestor._pluginSurfaceIsland === true)
      return true;
  }
  return false;
}

// A renderer can retain a callback, but not the plugin's authority to use it
// after a presentation or its source item is no longer current.
function guardedCallback(callback, current) {
  if (typeof callback !== "function")
    return undefined;
  let consumed = false;
  return function invokeWhileCurrent(...args) {
    if (consumed || !current())
      return undefined;
    consumed = true;
    return callback(...args);
  };
}
