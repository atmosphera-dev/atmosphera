.pragma library

// What a widget setting is worth: the saved value, or the registry's default when
// nothing is saved. false, 0 and "" are saved values. A widget and its settings page
// that read it here need no default of their own.
function value(row, metadata, key) {
  const saved = row?.[key];
  return saved !== undefined ? saved : metadata?.[key];
}
