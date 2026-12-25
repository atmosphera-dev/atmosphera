.pragma library

// What to do with the keyd layer file for a shortcut style. layer: {present,
// writable}. Only macos has keyd rules, so only macos needs the file.
//   "write"     the file can hold the style's layer
//   "absent"    keyd isn't set up here
//   "unneeded"  it can't be written, and the style works without it
//   "refused"   it can't be written, and the style needs it
// apply_keyd_layer in Scripts/bash/atmosphera-bindings-apply follows the same rule.
function step(environment, layer) {
    if (!layer.present)
        return "absent";
    if (layer.writable)
        return "write";
    return environment === "macos" ? "refused" : "unneeded";
}
