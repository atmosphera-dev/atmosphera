.pragma library

function isValidExplicitIdentity(value) {
  const type = typeof value;
  return type === "string" || type === "boolean" || (type === "number" && !Number.isNaN(value)) || Qt.isQtObject(value);
}

function sameExplicitIdentity(expected, actual) {
  return isValidExplicitIdentity(expected) && isValidExplicitIdentity(actual) && expected === actual;
}
