.pragma library

// Niri 1.0 is also the URI for older providers. Call once at component
// completion, not from a binding: readiness is live, API shape is not.
function hasStateApi(state) {
  return !!state && typeof state.initialStateReceived === "boolean" && typeof state.windowsSnapshot === "function";
}
