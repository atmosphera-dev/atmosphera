.pragma library

function retireChanges(changes, release, publishState, settle) {
    // Snapshot owners before release or a signal reenters admission.
    const retired = Object.values(changes).filter(release);
    if (publishState)
        publishState();
    retired.forEach(settle);
}

function key(workspace, screen, isNiri) {
    if (!workspace)
        return "";
    // Niri names are unique and follow the workspace, including across outputs.
    if (isNiri && workspace.name)
        return JSON.stringify(["name", workspace.name]);
    // Some facades synthesize an id for UI joins. When a backend supplies
    // routeId, only that value is suitable for persistent wallpaper keys.
    const id = isNiri ? workspace.idx : workspace.routeId ?? workspace.id;
    return id != null && id !== "" ? JSON.stringify(["screen", screen, id]) : "";
}

function routes(workspaces, screens, isNiri, global, activeUsesFocus) {
    const active = {};
    const first = {};
    for (const screen of screens) {
        const name = screen.name;
        let rows = workspaces.filter(row => row.output === name);
        if (global || rows.length === 0)
            rows = global ? workspaces : workspaces.filter(row => !row.output);
        const selected = rows.find(row => activeUsesFocus ? row.isFocused : row.isActive);
        const initial = rows.reduce((best, row) => !best || row.idx < best.idx ? row : best, null);
        if (selected)
            active[name] = key(selected, name, isNiri);
        if (initial)
            first[name] = key(initial, name, isNiri);
    }
    return { active, first };
}

function columnOffset(snapshot, screen) {
    if (!snapshot.ready)
        return 0;
    const workspace = snapshot.workspaces.find(row => row.output === screen && row.isActive);
    if (!workspace || workspace.activeWindowId == null)
        return 0;
    let activeColumn = 0;
    let columns = 0;
    for (const window of snapshot.windows) {
        if (window.workspaceId !== workspace.id || window.isFloating)
            continue;
        const column = window.layout?.posInScrollingLayout?.[0] || 0;
        columns = Math.max(columns, column);
        if (window.id === workspace.activeWindowId)
            activeColumn = column;
    }
    return activeColumn ? activeColumn - (columns + 1) / 2 : 0;
}

function parallaxActive(enabled, isNiri, useSolidColor) {
    return enabled && isNiri && !useSolidColor;
}

function parallaxOffset(active, snapshot, name, amount, invert) {
    return active ? columnOffset(snapshot, name) * amount * (invert ? 1 : -1) : 0;
}

function parallaxScale(active, zoom, autoZoom, width, offset) {
    return active ? Math.max(zoom, autoZoom && width > 0 ? 1 + 2 * Math.abs(offset) / width : 1) : 1;
}

function easing(easings, key, fallback) {
    return Object.prototype.hasOwnProperty.call(easings, key) ? easings[key] : fallback;
}

function activeKey(perWorkspace, active, name) {
    return perWorkspace ? active[name] || "" : "";
}

function changedScreens(screens, old, active) {
    return screens.filter(screen => old[screen.name] !== active[screen.name]).map(screen => screen.name);
}

function colorPaths(screens, old, getColorWallpaper) {
    const next = {};
    const changed = [];
    for (const screen of screens) {
        next[screen.name] = getColorWallpaper(screen.name);
        if (next[screen.name] !== old[screen.name])
            changed.push(screen.name);
    }
    return { next, changed };
}

function activeEntries(perWorkspace, active, wallpapers) {
    const entries = {};
    if (perWorkspace) {
        for (const name of Object.keys(active)) {
            const entry = wallpapers[activeKey(perWorkspace, active, name)];
            if (entry)
                entries[name] = entry;
        }
    }
    return entries;
}

function reserveWorkspaceTargets(targets, perWorkspace, restoreOutput, active) {
    const keys = Object.create(null);
    if (perWorkspace && !restoreOutput) {
        // Deleting an element during QV4 Set iteration can skip the next target.
        for (const name of Array.from(targets)) {
            const key = activeKey(perWorkspace, active, name);
            if (key)
                keys[name] = key;
            else
                targets.delete(name);
        }
    }
    return keys;
}

function usesWorkspaceSlots(perWorkspace, capability) {
    return perWorkspace && capability !== "unsupported";
}

function requestTargets(names, perWorkspace, restoreOutput, automatic, capability, active) {
    const targets = new Set(names);
    const manual = automatic !== true;
    const keys = reserveWorkspaceTargets(targets, usesWorkspaceSlots(perWorkspace, capability), restoreOutput, active);
    // A manual selection must not succeed for only a subset of its targets.
    if (manual && targets.size !== names.size)
        return { targets: [], keys: {}, reason: "workspace-route-unavailable" };
    return { targets: Array.from(targets), keys, reason: targets.size ? "" : "no-target" };
}

function reservationKey(keys, name, slot) {
    // A named workspace can move to another output while a decode is pending.
    return JSON.stringify([keys[name] || [name], slot]);
}
