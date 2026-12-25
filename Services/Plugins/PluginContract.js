.pragma library

// The only table that lists what each plugin entry point receives besides
// `pluginApi` (shared-loader design, section 3.1). Order is the contract order.
var ENTRY_POINTS = [
    "main",
    "barWidget",
    "controlCenterWidget",
    "desktopWidget",
    "panel",
    "settings",
    "desktopWidgetSettings",
    "launcherProvider",
    "lockScreen",
    "wallpapers"
];

var CONTEXT_NAMES = {
    "main": [],
    "barWidget": ["screen", "widgetId", "section", "sectionWidgetIndex", "sectionWidgetsCount"],
    "controlCenterWidget": ["screen", "widgetId", "section", "sectionWidgetIndex", "sectionWidgetsCount", "widgetSettings"],
    "desktopWidget": ["screen", "widgetData", "widgetIndex"],
    "panel": ["screen", "panelWorkArea"],
    "settings": [],
    "desktopWidgetSettings": ["widgetSettings"],
    "launcherProvider": [],
    "lockScreen": ["lockContext", "screen", "lockScreenApi"],
    "wallpapers": ["screenName", "filterText", "active"]
};

function entryPoints() {
    return ENTRY_POINTS.slice();
}

// A generic Settings page is an editor consumer, never a runtime writer.
function apiRole(entryPoint) {
    return entryPoint === "settings" ? "settings-editor" : "runtime";
}

function acceptsApi(entryPoint, api) {
    if (!api || typeof api !== "object" || !api.theme || typeof api.theme !== "object")
        return false;
    if (apiRole(entryPoint) !== "settings-editor")
        return api.apiRole !== "settings-editor";
    return api.apiRole === "settings-editor" && typeof api.field === "function" && typeof api.contentField === "function";
}

// A placed API may exist while its native overlay is still acquiring the row.
// That provisional object must not own a presentation or receive user input.
function placementReady(api) {
    return !!api && (api.placement == null || api.settingsReady === true);
}

// The settings of this placement can't be opened, so nothing is mounted until
// its entry changes. A replaced or retired API reports an error too, but there
// the successor is already on its way.
function placementFailed(api) {
    return !!api && api.placement != null && !api.settingsReady && !!api.settingsError && !api._retired && !api._placementReplaced;
}

// Both shell and standalone locker use this builder. The caller supplies the
// declared context names (the locker has an explicit, fixed context contract).
function initialProperties(entryPoint, api, context, declared, url) {
    if (!acceptsApi(entryPoint, api))
        throw new Error((apiRole(entryPoint) === "settings-editor" ? "settings-editor-api-required" : "themed-plugin-api-required") + (url ? ": " + String(url) : ""));
    const props = {"pluginApi": api};
    for (const name of contextNames(entryPoint)) {
        if (declared.includes(name) && context && Object.prototype.hasOwnProperty.call(context, name))
            props[name] = context[name];
    }
    return props;
}

// Unknown entry points (including inherited Object.prototype keys) give [].
function contextNames(entryPoint) {
    if (typeof entryPoint !== "string" || !Object.prototype.hasOwnProperty.call(CONTEXT_NAMES, entryPoint))
        return [];
    return CONTEXT_NAMES[entryPoint].slice();
}
