.pragma library

function normalizeStateSources(states, protectedKeys = []) {
    const keys = Object.keys(states).filter(key => !protectedKeys.includes(key) && states[key].sourceUrl === undefined);
    if (!keys.length)
        return states;
    const normalized = Object.assign({}, states);
    for (const id of keys) {
        // This migration owns sourceUrl, not the shape of the plugin's state.
        normalized[id] = Object.assign({}, states[id], { sourceUrl: states[id].sourceUrl || null });
    }
    return normalized;
}

// Pure decision logic for the plugins.json v5 migration (M11). No file or
// process access: the caller reads plugins.json and the plugin settings
// directory, passes them in, and applies the returned plan (M12).
//
// Profiles created before 2026-08-30 have no "Built-in" source, built-in
// plugins keyed "builtin:<id>" (or hashed from the old ".../Plugins" URL), and
// retired built-ins such as "noctalia-icons-legacy". New profiles get what
// Registry.writeSeedJson writes: keys "<sha256(builtinSourceUrl)[:6]>:<id>".

var BUILTIN_TAIL = "/builtin/plugins";
var OLD_BUILTIN_TAIL = "/Plugins";

function retainedSources(sources) {
    return sources.filter(source => source?.url !== "https://github.com/atmosphera/atmosphera-wallpapers");
}

function has(obj, key) {
    return Object.prototype.hasOwnProperty.call(obj, key);
}

function clone(value) {
    return JSON.parse(JSON.stringify(value));
}

function endsWith(text, tail) {
    return text.length >= tail.length && text.slice(text.length - tail.length) === tail;
}

function bareId(key) {
    var i = key.indexOf(":");
    return i < 0 ? key : key.slice(i + 1);
}

function isBuiltinSourced(key, state) {
    if (key.indexOf("builtin:") === 0)
        return true;
    var url = state.sourceUrl;
    return typeof url === "string" && url.indexOf("file://") === 0
            && (endsWith(url, BUILTIN_TAIL) || endsWith(url, OLD_BUILTIN_TAIL));
}

function planWallpaperCutover(states, builtinUrl, shippedKey) {
    const replace = [];
    const preserve = [];
    for (const [key, state] of Object.entries(states)) {
        if (bareId(key) !== "atmosphera-wallpapers")
            continue;
        if (key === shippedKey && state?.sourceUrl === builtinUrl)
            replace.push(key);
        else
            preserve.push(key);
    }
    return { replace, preserve };
}

function hasUrl(sources, url) {
    for (var i = 0; i < sources.length; i++) {
        if (sources[i] && sources[i].url === url)
            return true;
    }
    return false;
}

// input: { states, sources, shippedIds, builtinSourceUrl, currentHash, pluginSettingsFiles, protectedKeys }
// Returns: { states, sources, rekeys, removals, dropped, unsourced, settingsFileMoves }
function planV5(input) {
    var shipped = input.shippedIds || [];
    var files = input.pluginSettingsFiles || [];
    var builtinUrl = input.builtinSourceUrl;
    var currentHash = input.currentHash;
    var protectedKeys = input.protectedKeys || [];
    var inStates = input.states || {};
    var keys = Object.keys(inStates);

    var rekeys = [];
    var removals = [];
    var dropped = [];
    var unsourced = [];
    var settingsFileMoves = [];
    var out = {};
    // Every key that exists in the result so far (input keys plus rekey targets).
    var present = {};
    for (var p = 0; p < keys.length; p++)
        present[keys[p]] = true;

    for (var i = 0; i < keys.length; i++) {
        var key = keys[i];
        var state = inStates[key];

        // Rule 3: unsourced states are never touched.
        if (state === null || typeof state !== "object" || state.sourceUrl === null || state.sourceUrl === undefined) {
            if (state !== null && typeof state === "object")
                unsourced.push(key);
            out[key] = clone(state);
            continue;
        }

        // Rule 4: registry plugins are never touched.
        if (!isBuiltinSourced(key, state)) {
            out[key] = clone(state);
            continue;
        }

        var id = bareId(key);

        // Later migrations need Hot Corners' legacy settings and the old
        // built-in wallpaper bytes. Leave those folders and keys untouched.
        if (protectedKeys.includes(key) || isHotCornersKey(key) || id === "atmosphera-wallpapers") {
            out[key] = clone(state);
            continue;
        }

        // Rule 2: built-in-sourced but no longer shipped.
        if (shipped.indexOf(id) < 0) {
            removals.push(key);
            continue;
        }

        var newKey = currentHash + ":" + id;
        // Already in the current form.
        if (newKey === key || protectedKeys.includes(newKey)) {
            out[key] = clone(state);
            continue;
        }

        // Rule 1, duplicate: the current key already exists, keep it.
        if (has(present, newKey)) {
            dropped.push(key);
            continue;
        }

        // Rule 1: move the state to the current key.
        present[newKey] = true;
        var moved = clone(state);
        moved.sourceUrl = builtinUrl;
        out[newKey] = moved;
        rekeys.push({ from: key, to: newKey, id: id });

        // Settings file and its user config override, each skipped when its
        // own target already exists.
        var suffixes = ["", ".config"];
        for (var s = 0; s < suffixes.length; s++) {
            var suffix = suffixes[s];
            if (files.indexOf(key + suffix) >= 0 && files.indexOf(newKey + suffix) < 0)
                settingsFileMoves.push({ from: key + suffix + ".json", to: newKey + suffix + ".json" });
        }
    }

    // Rule 5: retain source preferences, except for the retired default URL.
    var sources = clone(retainedSources(input.sources || []));
    if (!hasUrl(sources, builtinUrl))
        sources.unshift({ name: "Built-in", url: builtinUrl, enabled: true });

    return {
        states: out,
        sources: sources,
        rekeys: rekeys,
        removals: removals,
        dropped: dropped,
        unsourced: unsourced,
        settingsFileMoves: settingsFileMoves
    };
}

// Old key -> current key for every plugin key the migration rekeyed or dropped.
// Rekeys map to their target; a dropped key maps to the current key that
// already exists. Removed keys are not in the map: their references stay.
function keyMapFor(plan, currentHash) {
    var map = {};
    for (var i = 0; i < plan.rekeys.length; i++)
        map[plan.rekeys[i].from] = plan.rekeys[i].to;
    for (var j = 0; j < plan.dropped.length; j++)
        map[plan.dropped[j]] = currentHash + ":" + bareId(plan.dropped[j]);
    return map;
}

// The key map of an earlier v5 run whose references were not saved, followed by
// this run's map: an earlier target that moved again leads to its new key.
function mergeKeyMaps(earlier, next) {
    var map = {};
    for (var from in earlier)
        map[from] = has(next, earlier[from]) ? next[earlier[from]] : earlier[from];
    return Object.assign(map, next);
}

// The pending key map file: old key -> current key. Null when it holds no map.
function parseKeyMap(text) {
    try {
        const value = JSON.parse(text);
        return value !== null && typeof value === "object" && !Array.isArray(value)
                && Object.keys(value).every(key => typeof value[key] === "string") ? value : null;
    } catch (error) {
        return null;
    }
}

// Where the old keys of a pending map lead in the states there are now. Another
// shell can have moved a built-in again, or removed it: then its key is missing.
// A folder it only found has a state without a source, and is the last choice.
// An old key that is a plugin itself needs no change.
function currentKeyMap(keyMap, states, currentHash) {
    const map = {};
    const missing = [];
    const followed = [];
    const installed = key => has(states, key) && states[key].uninstalled !== true;
    for (const from of Object.keys(keyMap)) {
        if (installed(from))
            continue;
        const id = bareId(keyMap[from]);
        const moved = Object.keys(states).filter(key => bareId(key) === id && isBuiltinSourced(key, states[key]) && installed(key));
        const target = [keyMap[from], currentHash + ":" + id].find(key => moved.includes(key))
                ?? (moved.length === 1 ? moved[0] : installed(keyMap[from]) ? keyMap[from] : null);
        if (target === null) {
            missing.push(from);
            continue;
        }
        map[from] = target;
        // A placement saved before the plugin moved again names the key between.
        if (target !== keyMap[from] && !has(map, keyMap[from])) {
            map[keyMap[from]] = target;
            followed.push({ between: keyMap[from], target: target });
        }
    }
    return { map: map, missing: missing, followed: followed };
}

// The pending key map once the plugin of this key is uninstalled: nothing is owed
// to it any more. Another plugin with the same id is none of the map's business.
function withoutPlugin(keyMap, key, state) {
    const left = Object.assign({}, keyMap);
    if (isBuiltinSourced(key, state))
        Object.keys(left).filter(from => bareId(left[from]) === bareId(key)).forEach(from => delete left[from]);
    return left;
}

function referencesKey(refs, key) {
    return Object.values(rewriteSettingsReferences(refs, { [key]: key }).touched).includes(true);
}

// Rewrites the id of one placement entry ("plugin:<key>") when <key> is in the
// map. Returns the new entry, or null when the entry is not affected. Every
// other property of the entry (instanceSettings, position, ...) is kept.
function rewriteEntry(entry, keyMap) {
    if (!entry || typeof entry !== "object" || typeof entry.id !== "string")
        return null;
    if (entry.id.indexOf("plugin:") !== 0)
        return null;
    var key = entry.id.slice(7);
    if (!has(keyMap, key))
        return null;
    return Object.assign({}, entry, { "id": "plugin:" + keyMap[key] });
}

// Copies an array-like value into a plain array. Settings.data's list<var>
// properties are not true JS arrays (Array.isArray is false), so they are read
// by length and index. Returns null for anything that is not array-like.
function toArray(value) {
    if (value === null || typeof value !== "object" || typeof value.length !== "number")
        return null;
    return Array.prototype.slice.call(value);
}

// Rewrites a list of placement entries. Returns { list, changed }. The result
// is a plain array (a copy when the input was array-like); a value that is not
// array-like is returned as it is.
function rewriteList(list, keyMap) {
    var items = toArray(list);
    if (items === null)
        return { list: list, changed: false };
    var changed = false;
    var out = [];
    for (var i = 0; i < items.length; i++) {
        var next = rewriteEntry(items[i], keyMap);
        if (next) {
            out.push(next);
            changed = true;
        } else {
            out.push(items[i]);
        }
    }
    return { list: out, changed: changed };
}

// Rewrites every list-valued section of a { left, center, right } object.
function rewriteSections(sections, keyMap) {
    if (!sections || typeof sections !== "object")
        return { value: sections, changed: false };
    var changed = false;
    var out = {};
    for (var name in sections) {
        var result = rewriteList(sections[name], keyMap);
        out[name] = result.list;
        if (result.changed)
            changed = true;
    }
    return { value: changed ? out : sections, changed: changed };
}

// refs: the placement-bearing settings, read from Settings.data:
//   { barWidgets: {left,center,right}, screenOverrides: [{name, widgets?: {...}}],
//     controlCenterShortcuts: {left,right}, monitorWidgets: [{name, widgets: [...]}],
//     lockScreenPlugin: "<key>" }
// Returns the same shape with rewritten values, plus touched: one boolean per
// group. The caller assigns only touched groups.
function rewriteSettingsReferences(refs, keyMap) {
    var bar = rewriteSections(refs.barWidgets, keyMap);
    var shortcuts = rewriteSections(refs.controlCenterShortcuts, keyMap);

    var overrides = toArray(refs.screenOverrides) || [];
    var overridesChanged = false;
    var overridesOut = [];
    for (var i = 0; i < overrides.length; i++) {
        var override = overrides[i];
        var section = override && typeof override === "object" ? rewriteSections(override.widgets, keyMap) : { changed: false };
        if (section.changed) {
            overridesChanged = true;
            overridesOut.push(Object.assign({}, override, { "widgets": section.value }));
        } else {
            overridesOut.push(override);
        }
    }

    var monitors = toArray(refs.monitorWidgets) || [];
    var monitorsChanged = false;
    var monitorsOut = [];
    for (var m = 0; m < monitors.length; m++) {
        var monitor = monitors[m];
        var widgets = monitor && typeof monitor === "object" ? rewriteList(monitor.widgets, keyMap) : { changed: false };
        if (widgets.changed) {
            monitorsChanged = true;
            monitorsOut.push(Object.assign({}, monitor, { "widgets": widgets.list }));
        } else {
            monitorsOut.push(monitor);
        }
    }

    var lock = refs.lockScreenPlugin;
    var lockChanged = typeof lock === "string" && has(keyMap, lock);

    return {
        barWidgets: bar.value,
        screenOverrides: overridesChanged ? overridesOut : overrides,
        controlCenterShortcuts: shortcuts.value,
        monitorWidgets: monitorsChanged ? monitorsOut : monitors,
        lockScreenPlugin: lockChanged ? keyMap[lock] : lock,
        touched: {
            barWidgets: bar.changed,
            screenOverrides: overridesChanged,
            controlCenterShortcuts: shortcuts.changed,
            monitorWidgets: monitorsChanged,
            lockScreenPlugin: lockChanged
        }
    };
}

// v6: the Hot Corners plugin is built into the shell. Every install of it is
// removed; enabled installs hand their corner commands to general.hotCorners.
// input: { states, settings: { <key>: { primary: text|null, legacy: text|null } },
//          core: { topLeft, topRight, bottomLeft, bottomRight } }
// Returns: { corners, removals, files, warnings }
var HOT_CORNERS_ID = "hot-corners";
var HOT_CORNERS_FIELDS = [
    ["TopLeft", "topLeft"],
    ["TopRight", "topRight"],
    ["BottomLeft", "bottomLeft"],
    ["BottomRight", "bottomRight"]
];

function isHotCornersKey(key) {
    return typeof key === "string" && key.indexOf("/") < 0 && bareId(key) === HOT_CORNERS_ID;
}

function hotCornersMigrationKeys(states, protectedKeys = []) {
    // Code-unit order, so the first install to provide a corner is deterministic.
    return Object.keys(states).filter(key => isHotCornersKey(key) && !protectedKeys.includes(key)).sort();
}

function planV6(input) {
    var states = input.states || {};
    var settings = input.settings || {};
    var core = input.core || {};
    var keys = hotCornersMigrationKeys(states, input.protectedKeys);

    var corners = {};
    var files = [];
    var warnings = [];
    for (var i = 0; i < keys.length; i++) {
        var key = keys[i];
        files.push("settings/plugins/" + key + ".json", "settings/plugins/" + key + ".config.json");
        var state = states[key];
        if (!state || typeof state !== "object" || state.enabled !== true)
            continue;
        var texts = has(settings, key) && settings[key] ? settings[key] : {};
        // The same precedence the plugin's settings owner uses.
        var text = typeof texts.primary === "string" ? texts.primary : typeof texts.legacy === "string" ? texts.legacy : null;
        if (text === null)
            continue;
        var parsed;
        try {
            parsed = JSON.parse(text);
        } catch (e) {
            warnings.push(key + ": settings are not valid JSON; no corner commands imported");
            continue;
        }
        var source = parsed && typeof parsed === "object" ? parsed.corners : null;
        if (!source || typeof source !== "object")
            continue;
        for (var f = 0; f < HOT_CORNERS_FIELDS.length; f++) {
            var from = HOT_CORNERS_FIELDS[f][0];
            var to = HOT_CORNERS_FIELDS[f][1];
            var value = source[from];
            if (typeof value !== "string" || value === "" || has(corners, to))
                continue;
            // Never overwrite a corner the user already set in the shell.
            if (typeof core[to] === "string" && core[to] !== "")
                continue;
            corners[to] = value;
        }
    }
    return {
        corners: corners,
        removals: keys,
        files: files,
        warnings: warnings
    };
}
