.pragma library

const failureCodes = [
    "source-unreachable", "source-stalled", "source-rejected", "catalog-invalid",
    "payload-invalid", "version-mismatch", "filesystem", "selection-conflict",
    "cleanup-pending", "internal"
];

function validManifest(value) {
    return value && typeof value.id === "string" && typeof value.version === "string";
}

function validValue(action, value) {
    const objectValue = value && typeof value === "object" && !Array.isArray(value);
    if (action === "ensure-data")
        return value === null;
    if (value === null)
        return action === "seed" || action.startsWith("capture-");
    if (!objectValue)
        return false;
    if (action === "catalog") {
        const ids = new Set();
        return Array.isArray(value.plugins) && value.plugins.every(plugin => {
            if (!plugin || typeof plugin.id !== "string" || !/^[a-zA-Z0-9_-]+$/.test(plugin.id)
                    || typeof plugin.version !== "string" || ids.has(plugin.id))
                return false;
            ids.add(plugin.id);
            return true;
        });
    }
    if (action === "stage")
        return validManifest(value);
    if (["activate", "rollback", "read", "remove", "seed"].includes(action)) {
        const allowEmpty = action === "read" || action === "remove";
        return (validManifest(value.manifest) || (allowEmpty && value.manifest === null))
            && (value.previous === null || typeof value.previous === "string");
    }
    return true;
}

function classifyProcessResult(action, process) {
    const diagnostic = process.stderr.trim() || process.error || "";
    if (process.exitCode === null && process.exitStatus === null)
        return {ok: false, code: "worker-launch", phase: action, detail: diagnostic};

    // Normal exit 1 carries a receipt. Any other unsuccessful exit is not
    // part of the worker protocol, regardless of what it printed.
    if (process.exitStatus !== 0 || ![0, 1].includes(process.exitCode))
        return {ok: false, code: "worker-crash", phase: action, detail: diagnostic};

    const malformed = {ok: false, code: "protocol-malformed", phase: action,
                       detail: diagnostic || "Invalid store outcome"};
    let outcome;
    try {
        outcome = JSON.parse(process.stdout);
    } catch (error) {
        return malformed;
    }

    if (!outcome || typeof outcome !== "object" || !Number.isInteger(outcome.v))
        return malformed;
    if (outcome.v !== 1)
        return {ok: false, code: "protocol-unknown", phase: action, detail: "Unsupported store protocol version: " + outcome.v};

    if (typeof outcome.ok !== "boolean" || typeof outcome.code !== "string" || typeof outcome.detail !== "string")
        return malformed;
    const sourcePhase = !outcome.ok && outcome.phase === "acquire" && ["catalog", "seed", "stage"].includes(action);
    if ((outcome.phase !== action && !sourcePhase) || outcome.ok !== (process.exitCode === 0))
        return malformed;

    if (outcome.ok) {
        if (outcome.code !== "ok" || !validValue(action, outcome.value))
            return malformed;
    } else {
        if (outcome.code === "ok" || Object.prototype.hasOwnProperty.call(outcome, "value"))
            return malformed;
        if (!failureCodes.includes(outcome.code))
            return {ok: false, code: "protocol-unknown", phase: action, detail: "Unrecognized store failure code"};
    }

    return outcome;
}
