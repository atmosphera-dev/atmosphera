.pragma library

function wallpaperSources(installed, states, unsupported) {
    const sources = [];
    for (const key of Object.keys(installed)) {
        const manifest = installed[key];
        if (unsupported[key] || !states[key]?.enabled || !manifest.entryPoints?.wallpapers)
            continue;
        sources.push({key, name: manifest.name, icon: manifest.icon || "wallpaper-selector"});
    }
    return sources;
}

function resolveActiveSource(sources, saved, localDiskKey) {
    return sources.find(source => source.key === saved) ?? sources.find(source => source.key === localDiskKey) ?? null;
}

function selectionTarget(screenName, allOutputs, slot) {
    // Loss of the selected output is not authority to broadcast.
    return allOutputs || screenName ? {screen: allOutputs ? undefined : screenName, slot} : null;
}
