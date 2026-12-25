.pragma library

// Fill {name} placeholders in one pass. Inserted values are plain text: they are
// never scanned for placeholders or replacement patterns such as "$&".
function interpolate(template, values) {
  const supplied = values ?? {};
  return template.replace(/\{([^{}]*)\}/g, (placeholder, name) => Object.prototype.hasOwnProperty.call(supplied, name) ? String(supplied[name]) : placeholder);
}
