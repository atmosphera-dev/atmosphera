.pragma library

// 0.14 is sideways-only. Preserve the tuning a vertical-only user was
// actually using, rather than migrating their unused horizontal controls.
function migrateParallaxTuning(saved, wasEnabled) {
    const axis = saved.parallaxDirection === "vertical" ? "v" : "h";
    const amount = saved[axis + "ParallaxAmount"];
    const duration = saved[axis + "ParallaxDuration"];
    return {
        enabled: wasEnabled === true,
        amount: Number.isFinite(amount) && amount >= 0 ? amount : (axis === "v" ? 11 : 20),
        duration: Number.isFinite(duration) && duration >= 0 ? Math.round(duration) : 300,
        easing: typeof saved.parallaxEasing === "string" ? saved.parallaxEasing : "OutCubic",
        invert: saved.invertDirection === true,
        autoZoom: saved.autoZoom === true,
        zoom: Number.isFinite(saved.zoomAmount) && saved.zoomAmount >= 1 ? saved.zoomAmount : 1.2
    };
}

function migrateCarouselTuning(saved, current) {
    const result = {};
    for (const key of Object.keys(saved)) {
        const value = saved[key];
        // The core schema intentionally does not have wallpaperDirectory.
        if (typeof current[key] === "string" && typeof value === "string"
            || typeof current[key] === "number" && Number.isFinite(value))
            result[key] = value;
    }
    return result;
}

function isRetired(retired, id) {
    return Object.prototype.hasOwnProperty.call(retired, id);
}

function collectCandidates(installed, states, retired, pluginId) {
    const candidates = new Map();
    let disabled = false;
    for (const key of Object.keys(installed).sort()) {
        const id = pluginId(key);
        if (!isRetired(retired, id))
            continue;
        const state = states[key];
        if (state.enabled) {
            // Remember the enable preference even if settings must migrate on the next startup.
            state.wallpaperRetirementWasEnabled = true;
            state.enabled = false;
            disabled = true;
        }
        const wasEnabled = state.wallpaperRetirementWasEnabled === true;
        if (!candidates.has(id) || (wasEnabled && !candidates.get(id).wasEnabled))
            candidates.set(id, { key, wasEnabled });
    }
    return { candidates, disabled };
}

function readPlan(candidates, seen, retired, currentFile, legacyFile) {
    const pending = Array.from(candidates.entries()).filter(([id]) => !seen.includes(id));
    const files = [];
    for (const [id, candidate] of pending) {
        if (retired[id].replacement)
            files.push(currentFile(candidate.key), legacyFile(candidate.key));
    }
    return { pending, files };
}

function migrationPlan(pending, seen, texts, retired, carousel, reportError) {
    let index = 0;
    const changes = [];
    const notices = [];
    for (const [id, candidate] of pending) {
        const retirement = retired[id];
        if (retirement.replacement) {
            const text = texts[index] ?? texts[index + 1];
            index += 2;
            try {
                const saved = text === null ? {} : JSON.parse(text);
                if (!saved || typeof saved !== "object" || Array.isArray(saved))
                    throw new Error("expected plugin settings object");
                const migrated = retirement.replacement === "parallax" ? migrateParallaxTuning(saved, candidate.wasEnabled) : migrateCarouselTuning(saved, carousel);
                for (const field of Object.keys(migrated))
                    changes.push([retirement.replacement + "." + field, migrated[field]]);
            } catch (exception) {
                reportError(candidate.key, exception);
                continue;
            }
        }
        seen.push(id);
        notices.push({message: retirement.notice, destination: retirement.destination});
    }
    return { changes, notices };
}

function finishSave(status, changes, previous, read, write) {
    if (status === "saved")
        return true;
    for (let i = 0; i < changes.length; ++i) {
        const [path, value] = changes[i];
        if (JSON.stringify(read(path)) === JSON.stringify(value))
            write(path, previous[i]);
    }
    return false;
}

function availablePlugins(rows, retired, downloaded, enabled) {
    const available = rows.filter(row => !retired(row.key));
    return available.map(function pluginAvailability(row) {
        const isDownloaded = downloaded(row.key);
        return Object.assign({}, row, { downloaded: isDownloaded, enabled: isDownloaded && enabled(row.key) });
    });
}

function noticeMessage(notices, translate) {
    return notices.map(notice => translate(notice.message)).join("\n");
}

function noticeDestination(notices) {
    // When both kinds retire during the same boot, keep one toast and point
    // to the explicitly configured destination. Wallpaper is the legacy route.
    return notices.find(notice => notice.destination)?.destination ?? "wallpaper";
}
