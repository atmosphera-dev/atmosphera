.pragma library

function isWallhavenCatalogEntry(pluginId, sourceUrl) {
    return pluginId === "wallhaven" && sourceUrl === "https://github.com/atmosphera-dev/atmosphera-plugins";
}

function importLegacyWallhavenSettings(legacy, saved, sourceForKey) {
    const keys = {
        wallhavenApiKey: "apiKey",
        wallhavenCategories: "categories",
        wallhavenOrder: "order",
        wallhavenPurity: "purity",
        wallhavenQuery: "query",
        wallhavenRatios: "ratios",
        wallhavenResolutionHeight: "resolutionHeight",
        wallhavenResolutionMode: "resolutionMode",
        wallhavenResolutionWidth: "resolutionWidth",
        wallhavenSorting: "sorting"
    };
    const changes = {};
    for (const [oldKey, newKey] of Object.entries(keys)) {
        if (Object.prototype.hasOwnProperty.call(saved, newKey))
            continue;
        const source = sourceForKey(oldKey);
        if ((source === "legacy" || source === "wallpaper") && typeof legacy[oldKey] === "string")
            changes[newKey] = legacy[oldKey];
    }
    return changes;
}

function wallhavenOfferNeeded(wallpapers, installed, dismissed) {
    return !installed && !dismissed && Object.values(wallpapers).some(path =>
        typeof path === "string" && path.split("/").pop().startsWith("wallhaven-"));
}
