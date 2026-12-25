.pragma library

function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isOptionalString(value) {
  return value === undefined || typeof value === "string";
}

// Name and run flags may be left out, but not have the wrong type.
function problem(record) {
  if (!isRecord(record))
    return "not a record";
  if (!isOptionalString(record.name))
    return "name";
  if (record.runArgs !== undefined && (!Array.isArray(record.runArgs) || !record.runArgs.every(arg => typeof arg === "string")))
    return "runArgs";
  if (!isOptionalString(record.workingDirectoryArg))
    return "workingDirectoryArg";
  return isOptionalString(record.exec) ? "" : "exec";
}

// Reads one terminals.json. A bad record is left out by itself; the problems
// name what was wrong, never what the file contains.
function read(text) {
  const result = { entries: [], problems: [] };
  if (!text || !text.trim())
    return result;
  let source;
  try {
    source = JSON.parse(text);
  } catch (error) {
    result.problems.push("not valid JSON");
    return result;
  }
  if (!isRecord(source)) {
    result.problems.push("not an object");
    return result;
  }
  for (const [id, record] of Object.entries(source)) {
    const wrong = id ? problem(record) : "empty id";
    if (wrong)
      result.problems.push(wrong);
    else
      result.entries.push([id, record]);
  }
  return result;
}

// Later sources win. Without a prototype, only listed terminals can be found.
function merge(sources) {
  const terminals = Object.create(null);
  for (const entries of sources)
    for (const [id, record] of entries)
      terminals[id] = record;
  return terminals;
}

function has(terminals, id) {
  return !!id && Object.prototype.hasOwnProperty.call(terminals, id);
}

// A copy, because callers build their own command on it.
function runArgs(terminals, id) {
  return has(terminals, id) ? (terminals[id].runArgs || []).slice() : [];
}

function workingDirectoryArg(terminals, id) {
  return has(terminals, id) ? terminals[id].workingDirectoryArg || "" : "";
}

function installed(terminals, isInstalled) {
  return Object.keys(terminals).filter(isInstalled).map(id => ({ "id": id, "name": terminals[id].name || id })).sort((a, b) => a.name.localeCompare(b.name));
}
