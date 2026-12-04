.pragma library

function forwardRequest(change, path, target, settle) {
  function reportSettlement(result) {
    const ok = result.state === "ready";
    settle({ ok: ok, reason: ok ? "" : result.detail?.code || result.state });
  }
  change(path, target?.screen, target?.slot, null, null, reportSettlement, false, target?.scope);
}

function pathsFromEntry(entry) {
  if (!entry)
    return { light: "", dark: "" };
  if (typeof entry === "string")
    return { light: entry, dark: entry };
  return { light: entry.light || "", dark: entry.dark || "" };
}

function snapshot(wallpapers) {
  const copy = Object.create(null);
  for (const name of Object.keys(wallpapers))
    copy[name] = pathsFromEntry(wallpapers[name]);
  return copy;
}

function invalidTarget(scope, screen, slot) {
  return scope !== undefined && (scope !== "output" || typeof screen !== "string" || !screen || (slot !== "light" && slot !== "dark"));
}

function clearsSlot(restoreOutput, path) {
  return restoreOutput && path === "";
}

function updatedEntry(oldEntry, path, slot, linked) {
  const previous = pathsFromEntry(oldEntry);
  if (linked)
    return { light: path, dark: path };
  if (slot === "dark")
    return { light: previous.light, dark: path };
  return { light: path, dark: previous.dark };
}

function notifyRestoredPath(notify, screen, before, after) {
  if (after !== before)
    notify(screen, after);
}
