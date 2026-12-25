.pragma library

function canonical(value) {
  if (Array.isArray(value))
    return value.map(canonical);
  if (value === null || typeof value !== "object")
    return value;
  return Object.keys(value).sort().map(key => [key, canonical(value[key])]);
}

// Whether two maps of display records say the same, in any key order.
function same(left, right) {
  return JSON.stringify(canonical(left ?? {})) === JSON.stringify(canonical(right ?? {}));
}

// The record of one display, or null. Names such as "constructor" are not
// records just because every object has them.
function find(records, name) {
  return name && Object.prototype.hasOwnProperty.call(records ?? {}, name) ? records[name] : null;
}
