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

function sourceSettingsManifest(activeSource, installed) {
    const manifest = installed[activeSource?.key];
    return manifest?.entryPoints?.settings ? manifest : null;
}

function openSourceSettings(activeManifest, open) {
    const manifest = activeManifest();
    return !!manifest && open(manifest, () => activeManifest() === manifest);
}

function selectionTarget(screenName, allOutputs, slot) {
    // Loss of the selected output is not authority to broadcast.
    return allOutputs || screenName ? {screen: allOutputs ? undefined : screenName, slot} : null;
}

function acceptsPanelTarget(selected, explicit) {
    if (explicit === undefined || explicit === null)
        return true;
    if (typeof explicit !== "object" || Array.isArray(explicit))
        return false;
    return (explicit.screen === undefined || explicit.screen === selected.screen)
        && (explicit.slot === undefined || explicit.slot === selected.slot)
        && (explicit.scope === undefined || (explicit.scope === "output" && !!selected.screen
            && explicit.screen === selected.screen && explicit.slot === selected.slot));
}
