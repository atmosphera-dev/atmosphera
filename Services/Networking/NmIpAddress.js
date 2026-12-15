.pragma library

// Admit octets before converting anything: Uint8Array construction would wrap
// invalid numeric arrays and hide the malformed wire value.
function octets(value) {
  if (value === null || value === undefined)
    return null;
  var bytes;
  if (value instanceof ArrayBuffer) {
    if (value.byteLength !== 16)
      return null;
    bytes = new Uint8Array(value);
  } else if (Array.isArray(value) || ArrayBuffer.isView(value)) {
    if (value.length !== 16)
      return null;
    bytes = value;
  } else {
    return null;
  }
  var result = [];
  for (var i = 0; i < 16; i++) {
    var byte = bytes[i];
    if (typeof byte !== "number" || !Number.isInteger(byte) || byte < 0 || byte > 255)
      return null;
    result.push(byte);
  }
  return result;
}

function formatGroups(groups) {
  var bestStart = -1, bestLength = 1;
  for (var i = 0; i < groups.length;) {
    if (groups[i] !== 0) {
      i++;
      continue;
    }
    var start = i;
    while (i < groups.length && groups[i] === 0)
      i++;
    if (i - start > bestLength) {
      bestStart = start;
      bestLength = i - start;
    }
  }
  var text = groups.map(group => group.toString(16));
  if (bestStart < 0)
    return text.join(":");
  return text.slice(0, bestStart).join(":") + "::" + text.slice(bestStart + bestLength).join(":");
}

function ipv6(value) {
  var bytes = octets(value);
  if (!bytes)
    return "";
  var groups = [];
  for (var i = 0; i < 16; i += 2)
    groups.push(bytes[i] * 256 + bytes[i + 1]);
  return formatGroups(groups);
}

function nameservers(isIpv6, values) {
  var result = [];
  // PropertiesChanged may expose a Qt sequence while GetAll yields an array.
  for (var value of Array.from(values || [])) {
    var address = isIpv6 ? ipv6(value) : value && typeof value.address === "string" ? value.address : "";
    if (address)
      result.push(address);
  }
  return result;
}
