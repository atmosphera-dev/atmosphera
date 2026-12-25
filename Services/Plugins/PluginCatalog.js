.pragma library

// One row of the Available page. The catalog is someone else's file; what is
// measured and shown as a description is always a text.
function row(plugin, source, snapshot, key) {
    return Object.assign({}, plugin, {
        description: typeof plugin.description === "string" ? plugin.description : "",
        source: source,
        snapshot: snapshot,
        key: key
    });
}
