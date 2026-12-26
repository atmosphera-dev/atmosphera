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

function samePath(path, other, normalize) {
    return !!path && !!other && normalize(path) === normalize(other);
}

// Returns the number of the theme generation this started, 0 if it started none.
function refreshWallpaperTheme(name, monitor, useWallpaperColors, lastScheme, refresh) {
    if (name !== monitor)
        return 0;
    if (useWallpaperColors)
        return refresh.wallpaper();
    if (lastScheme)
        return refresh.templates(lastScheme);
    refresh.scheme();
    return 0;
}

function resolveChangeSlot(slot, darkMode) {
    if (slot === "light" || slot === "dark")
        return slot;
    return darkMode ? "dark" : "light";
}

function isScreenPublication(screenName, targetScreen) {
    return screenName === targetScreen?.name;
}

function directoryChangeScreens(screens, defaultOnly, monitorConfig) {
    const names = [];
    for (const screen of screens) {
        if (!defaultOnly || !monitorConfig(screen.name)?.directory)
            names.push(screen.name);
    }
    return names;
}

// The folder each connected output reads, by output name.
function screenDirectories(screens, directoryOf) {
    const directories = {};
    for (const screen of screens)
        directories[screen.name] = directoryOf(screen.name);
    return directories;
}

function changedDirectories(previous, next) {
    return Object.keys(next).filter(name => previous[name] !== next[name]);
}

function forgetBrowsePaths(paths, screenNames) {
    const remaining = Object.assign({}, paths);
    for (const name of screenNames)
        delete remaining[name];
    return remaining;
}

function configuredWallpaperPaths(directory, screenName, entries) {
    if (!directory)
        return [];
    return entries(screenName).map(entry => entry.path);
}

function initialSelection(selection, paths, screenName, currentPath) {
    if (selection !== "" || paths.length === 0)
        return selection;
    const current = currentPath(screenName);
    return paths.includes(current) ? current : paths[0];
}

// The automatic choice stands while it is shown, once its picture has loaded,
// and only for the folder it came from.
function acceptedSuggestion(suggested, shown, validated, directory) {
    return suggested === shown && suggested === validated && isInside(suggested, directory) ? suggested : "";
}

// Whether any output, connected or not, already has a wallpaper of its own.
function wallpaperChosen(entries, solidColor, perWorkspace) {
    return solidColor || perWorkspace || Object.values(entries).some(entry => !!(entry.light || entry.dark));
}

// What setup applies. A pick always counts, a suggestion only when it is allowed.
function setupChoice(selected, suggested, allowed) {
    const automatic = !selected && !!suggested && allowed;
    return { path: selected || (automatic ? suggested : ""), automatic };
}

// Why a setup wallpaper was not applied everywhere, or null.
function setupError(outcome) {
    if (outcome.state === "ready" && outcome.names.length === outcome.targets.length)
        return null;
    const code = outcome.state === "ready" ? "superseded" : outcome.state === "cancelled" ? outcome.detail.code : "unavailable";
    return { code: "setup-wallpaper-" + code, imageCode: outcome.detail.code || "", reason: outcome.detail.reason || "" };
}

function apply(entry, target, darkMode, service) {
    if (!entry || entry.isDirectory || !entry.path)
        return null;
    const slot = resolveChangeSlot(target?.appearance, darkMode);
    function complete(success, names, detail) {
        if (success && target?.restoreFavoriteTheme !== false) {
            const path = detail?.originalPath ?? entry.path;
            for (const name of names)
                service.applyFavoriteTheme(path, name, slot);
        }
        if (target?.onComplete)
            target.onComplete(success, names, detail);
    }
    return service.changeWallpaper(entry.path, target?.screenName, slot, complete, entry.retentionDirectory, target?.onSettled);
}

function isInside(path, directory) {
    return directory && (path === directory || path.startsWith(directory.endsWith("/") ? directory : directory + "/"));
}

function entry(path, isDirectory) {
    return { path, name: path.split("/").pop(), isDirectory: !!isDirectory };
}

function listPaths(lists, screenName) {
    return screenName != undefined ? lists[screenName]?.files ?? [] : [];
}

function libraryEntries(lists, screenName, configuredFavorites) {
    const favoritePaths = new Set();
    for (let i = 0; i < configuredFavorites.length; ++i)
        favoritePaths.add(configuredFavorites[i].path);
    const favorites = [];
    const rest = [];
    for (const path of listPaths(lists, screenName)) {
        (favoritePaths.has(path) ? favorites : rest).push(entry(path, false));
    }
    return favorites.concat(rest);
}

function currentPath(screenName, appearance, darkMode, getPath) {
    return getPath(screenName, appearance ?? (darkMode ? "dark" : "light"));
}

function browsePath(stored, rootPath) {
    return stored !== undefined && isInside(stored, rootPath) ? stored : rootPath;
}

function canBrowse(screenName, path, rootPath) {
    return !!screenName && !!isInside(path, rootPath);
}

function applyManual(library, entry, screenName, allScreens, options) {
    // A disappearing picker output must not turn a one-output pick into a broadcast.
    if (!allScreens && !screenName)
        return null;
    return library.apply(entry, Object.assign({}, options, { screenName: allScreens ? undefined : screenName }));
}

function previewState(path, visible) {
    return path && visible ? "loading" : "idle";
}

function previewOutcome(generation, current, output, success, detail) {
    if (current !== generation)
        return null;
    return { state: success ? "ready" : "unavailable", reason: success ? "" : detail.reason, cachedPath: success ? output : null };
}
