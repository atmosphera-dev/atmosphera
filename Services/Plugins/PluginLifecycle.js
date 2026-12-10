.pragma library

const absent = Object.freeze({phase: "absent", generation: 0});

// Invalid events, including completions for an older generation, publish nothing.
function transition(previous, event) {
    const current = previous || absent;
    const phase = current.phase;
    const generation = event.generation;
    if (event.type === "begin") {
        if ((phase !== "absent" && phase !== "failed") || !Number.isSafeInteger(generation) || generation <= current.generation)
            return null;
        return Object.freeze({phase: "loading", generation});
    }
    if (generation !== current.generation)
        return null;
    switch (event.type) {
    case "ready":
        if (phase !== "loading" || !event.runtime?.api || !event.directory || !event.selections)
            return null;
        if ((event.runtime.api.pluginDir && event.runtime.api.pluginDir !== event.directory)
                || Object.values(event.selections).some(selection => !selection?.component || selection.revisionId !== event.directory))
            return null;
        return Object.freeze({phase: "ready", generation, directory: event.directory,
                              api: event.runtime.api, runtime: Object.freeze(event.runtime),
                              selections: Object.freeze(event.selections)});
    case "fail":
        return phase === "loading" ? Object.freeze({phase: "failed", generation, error: event.error}) : null;
    case "cancel":
        return phase === "loading" ? Object.freeze({phase: "absent", generation}) : null;
    case "retire":
        // An owner can need to drain even if the load never published a runtime.
        return phase !== "retiring" ? Object.freeze({phase: "retiring", generation}) : null;
    case "release":
        return phase === "retiring" ? Object.freeze({phase: "absent", generation}) : null;
    default:
        return null;
    }
}

function isCurrent(record, generation) {
    return record?.phase === "ready" && record.generation === generation;
}

function resolve(record, placement) {
    if (!isCurrent(record, placement?.generation ?? record?.generation))
        return null;
    const selection = placement?.entryPoint ? record.selections[placement.entryPoint] : null;
    if (placement?.entryPoint && !selection)
        return null;
    return {generation: record.generation, api: record.api, directory: record.directory, selection};
}

function loadedView(records) {
    const view = Object.create(null);
    for (const key of Object.keys(records)) {
        if (records[key].phase === "ready")
            view[key] = records[key].runtime;
    }
    return Object.freeze(view);
}
