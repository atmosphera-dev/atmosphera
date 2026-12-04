.pragma library

function notAttemptedEntries(manifest) {
  const declared = manifest?.entryPoints ?? {};
  return Object.keys(declared).filter(key => typeof declared[key] === "string" && declared[key]).map(key => entry(key, declared[key], "none", "not-attempted"));
}

function entry(entryPoint, relativeEntryFile, phase, status, errors = []) {
  return {entryPoint, relativeEntryFile, phase, status, errors};
}

function withEntry(entries, result) {
  return entries.some(row => row.entryPoint === result.entryPoint)
    ? entries.map(row => row.entryPoint === result.entryPoint ? result : row)
    : [...entries, result];
}

function receipt(pluginKey, requestId, requestedRevisionId, servingRevisionId, outcome, entries, viewId = undefined) {
  const result = {pluginKey, requestId, requestedRevisionId, servingRevisionId, outcome, entries};
  if (viewId !== undefined)
    result.viewId = viewId;
  return result;
}

function nativeRevision(directory) {
  return typeof directory === "string" && directory.startsWith("/") ? directory.replace(/\/+$/, "") || "/" : null;
}

function nativeCompletion(request, serving, outcome, error) {
  return Object.assign(receipt(request.pluginKey, request.requestId, request.requestedRevisionId, serving, outcome, request.entries), {ok: !error, error: error || null});
}

function replacementOutcome(result) {
  if (result.status === "completed")
    return "loaded";
  if (result.status === "cancelled" || result.error?.code === "plugin-load-cancelled")
    return "cancelled";
  return "failed";
}

function diagnostics(text, root, relativeEntryFile) {
  const prefix = root.endsWith("/") ? root : root + "/";
  return String(text).trim().split(/\r?\n/).filter(Boolean).map(line => diagnostic(line, prefix, relativeEntryFile));
}

function diagnostic(text, prefix, relativeEntryFile) {
  const location = /^(file:\/\/[^\n]+?|\/[^\n]+?):([0-9]+)(?::([0-9]+))?:\s*([\s\S]*)$/.exec(text);
  if (location) {
    let path = location[1];
    if (path.startsWith("file://")) {
      path = path.slice("file://".length);
      try { path = decodeURIComponent(path); } catch (error) {}
    }
    if (path.startsWith(prefix)) {
      const error = {relativeFile: path.slice(prefix.length), message: location[4]};
      if (Number(location[2]) > 0)
        error.line = Number(location[2]);
      if (Number(location[3]) > 0)
        error.column = Number(location[3]);
      return error;
    }
  }
  return {relativeFile: relativeEntryFile, message: text};
}
