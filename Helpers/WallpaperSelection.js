.pragma library

// Shared read-only interpretation of legacy and split wallpaper cache entries.
function effective(entry, darkMode) {
    if (!entry)
        return "";
    if (typeof entry === "string")
        return entry;
    return darkMode ? entry.dark || entry.light || "" : entry.light || entry.dark || "";
}

function select(wallpapers, screens, name, darkMode, fallback) {
    var own = effective(wallpapers[name], darkMode);
    if (own)
        return own;
    for (var i = 0; i < screens.length; ++i) {
        if (screens[i].name !== name && wallpapers[screens[i].name])
            return effective(wallpapers[screens[i].name], darkMode) || fallback || "";
    }
    return fallback || "";
}

function workspacePath(entry, wallpapers, screens, name, darkMode, fallback) {
    return effective(entry, darkMode) || select(wallpapers, screens, name, darkMode, fallback);
}

function workspaceEntryForWrite(entry, linked, wallpapers, screens, name, fallback) {
    if (entry || linked)
        return entry;
    // A new split override replaces both inherited paths during resolution.
    return {
        light: select(wallpapers, screens, name, false, fallback),
        dark: select(wallpapers, screens, name, true, fallback),
    };
}

function colorWallpaper(name, perWorkspace, useSolidColor, first, getWallpaper, getWorkspaceWallpaper) {
    if (!perWorkspace || useSolidColor)
        return getWallpaper(name);
    return getWorkspaceWallpaper(name, first[name] || "");
}
function colorMonitor(configured, screens) {
    return configured || screens[0]?.name || "";
}

function refreshWallpaperTheme(name, monitor, useWallpaperColors, lastScheme, refresh) {
    if (name !== monitor)
        return;
    if (useWallpaperColors)
        refresh.wallpaper();
    else if (lastScheme)
        refresh.templates(lastScheme);
    else
        refresh.scheme();
}
