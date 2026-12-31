.pragma library

// Approvals belong to exact paths in one request snapshot, not to a persistent
// "all" mode. A newly existing destination must still get its own question.
function remaining(existing, approved) {
    var known = new Set(approved);
    return existing.filter(path => !known.has(path));
}

function approve(approved, pending, all) {
    return Array.from(new Set(approved.concat(all ? pending : pending.slice(0, 1))));
}

function itemForPath(items, path) {
    return items.find(item => item.path === path) || null;
}
