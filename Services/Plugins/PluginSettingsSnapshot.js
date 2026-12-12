.pragma library
.import ConfigQml 1.0 as Config
.import "PluginSettingsRead.js" as Read

function barObservation(row) {
  const p = row?.placement;
  return row?.hostKind === "bar" && row.entryPoint === "barWidget" && row.status === "instantiated"
    && typeof row.viewId === "string" && !!row.viewId && typeof p?.output === "string" && !!p.output
    && ["top", "bottom", "left", "right"].includes(p.edge) && ["left", "center", "right"].includes(p.section)
    && Number.isSafeInteger(p.index) && p.index >= 0;
}

function sameBarObservation(row, selected) {
  return barObservation(row) && row.viewId === selected.viewId && row.hostId === selected.hostId
    && row.revisionId === selected.revisionId && row.placement.output === selected.placement.output
    && row.placement.edge === selected.placement.edge && row.placement.section === selected.placement.section
    && row.placement.index === selected.placement.index;
}

function member(value, key) {
  return value != null && Object.prototype.hasOwnProperty.call(value, key) ? value[key] : undefined;
}

function project(node, value, shipped, copy) {
  const kind = node.valueType;
  const collection = kind === Config.ConfigValue.List || kind === Config.ConfigValue.Map;
  const element = collection ? node.children[0] : null;
  if (node.sensitive || element?.sensitive)
    return shipped === undefined ? undefined : copy(shipped);
  if (value === undefined || value === null)
    return value;
  if (kind === Config.ConfigValue.List)
    return value.map((item, i) => project(element, item, member(shipped, i), copy));
  if (kind === Config.ConfigValue.Map) {
    const result = Object.create(null);
    for (const key of Object.keys(value))
      result[key] = project(element, value[key], member(shipped, key), copy);
    return result;
  }
  if (kind === Config.ConfigValue.Record) {
    const result = Object.create(null);
    for (const child of node.children) {
      const projected = project(child, member(value, child.key), member(shipped, child.key), copy);
      if (projected !== undefined)
        result[child.key] = projected;
    }
    return result;
  }
  // A primitive declaration must never forward a compound value.
  return typeof value === "object" || typeof value === "function" ? undefined : value;
}

// Walk the exact resolved declarations the native owner constructed, not the
// installed manifest (which need not describe the version being served).
function settings(store, source) {
  const group = Array.from(store.schema.children).find(node => node.key === "settings");
  if (!group || !source)
    return null;
  const copy = value => store.copyValue(value);
  const result = Object.create(null);
  for (const node of group.children) {
    const current = source[node.key];
    const value = project(node, current === undefined ? undefined : copy(current), node.defaultValue, copy);
    if (value !== undefined)
      result[node.key] = value;
  }
  return Read.freeze(result);
}
