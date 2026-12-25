.pragma library

const failureCodes = [
    "source-unreachable", "source-stalled", "source-rejected", "source-cache", "catalog-invalid",
    "payload-invalid", "version-mismatch", "filesystem", "selection-conflict",
    "cleanup-pending", "internal"
];

function validManifest(value) {
    return value && typeof value.id === "string" && typeof value.version === "string";
}

function validInstallKeys(value) {
    return Array.isArray(value) && value.every(key => typeof key === "string" && /^(?:(?:[a-f0-9]{6}|builtin):)?[a-zA-Z0-9_-]+$/.test(key));
}

function validWallpaperMigration(value) {
    return validInstallKeys(value.retired) && validInstallKeys(value.preserved)
        && (value.localDiskSeeded === undefined || typeof value.localDiskSeeded === "boolean")
        && Array.isArray(value.settings) && value.settings.every(edit => Array.isArray(edit) && edit.length === 2
            && Array.isArray(edit[0]) && edit[0].length > 0 && edit[0].every(part => typeof part === "string"));
}

function validValue(action, value, args = []) {
    const objectValue = value && typeof value === "object" && !Array.isArray(value);
    if (action === "ensure-data")
        return value === null;
    if (action === "install-keys" || action === "protected-migration-keys")
        return validInstallKeys(value);
    if (value === null)
        return action === "seed" || action.startsWith("capture-");
    if (!objectValue)
        return false;
    if (action === "resolve")
        return validSnapshot(value);
    if (action === "catalog-source")
        return value.snapshot && validSnapshot(value.snapshot) && validValue("catalog", value.catalog);
    if (action === "stage-source")
        return validStageSource(value, args);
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
    if (action === "migrate-wallpapers")
        return validWallpaperMigration(value);
    if (["activate", "rollback", "read", "remove", "seed"].includes(action)) {
        const allowEmpty = action === "read" || action === "remove";
        return (validManifest(value.manifest) || (allowEmpty && value.manifest === null))
            && (value.previous === null || typeof value.previous === "string");
    }
    return true;
}

function validStageSource(value, args) {
    if (!value.snapshot || !validSnapshot(value.snapshot) || args.length < 2 || !Array.isArray(value.rows)
            || value.rows.length !== args.length - 1)
        return false;
    let request;
    try {
        request = JSON.parse(args[0]);
    } catch (error) {
        return false;
    }
    const snapshot = value.snapshot;
    if (typeof request !== "string" && (!request || !validSnapshot(request)
            || Object.keys(snapshot).some(key => snapshot[key] !== request[key])))
        return false;
    return value.rows.every((row, index) => row?.key === args[index + 1]
        && validateOutcome("stage", row.outcome, row.outcome?.ok === true) === "");
}

function validSnapshot(snapshot) {
    if (snapshot.kind === "local")
        return Object.keys(snapshot).length === 2 && typeof snapshot.path === "string" && snapshot.path.startsWith("/");
    return snapshot.kind === "git" && Object.keys(snapshot).length === 3 && typeof snapshot.url === "string"
        && !!snapshot.url.trim() && typeof snapshot.commit === "string" && /^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(snapshot.commit);
}

function validWarning(warning) {
    return warning?.v === 1 && warning.ok === false && warning.code === "source-cache"
        && warning.phase === "evict" && typeof warning.detail === "string" && !Object.prototype.hasOwnProperty.call(warning, "value");
}

function validateOutcome(action, outcome, success, args = []) {
    if (!outcome || typeof outcome !== "object" || !Number.isInteger(outcome.v))
        return "protocol-malformed";
    if (outcome.v !== 1)
        return "protocol-unknown";
    if (typeof outcome.ok !== "boolean" || typeof outcome.code !== "string" || typeof outcome.detail !== "string")
        return "protocol-malformed";
    if (Object.prototype.hasOwnProperty.call(outcome, "warning") && !validWarning(outcome.warning))
        return "protocol-malformed";
    const sourcePhase = !success && outcome.phase === "acquire"
        && ["resolve", "catalog", "catalog-source", "seed", "stage", "stage-source"].includes(action);
    if ((outcome.phase !== action && !sourcePhase) || outcome.ok !== success)
        return "protocol-malformed";
    if (success)
        return outcome.code === "ok" && validValue(action, outcome.value, args) ? "" : "protocol-malformed";
    if (outcome.code === "ok" || Object.prototype.hasOwnProperty.call(outcome, "value"))
        return "protocol-malformed";
    return failureCodes.includes(outcome.code) ? "" : "protocol-unknown";
}

function classifyProcessResult(action, process, args = []) {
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

    const code = validateOutcome(action, outcome, process.exitCode === 0, args);
    if (code === "protocol-malformed")
        return malformed;
    if (code === "protocol-unknown")
        return {ok: false, code, phase: action, detail: outcome.v !== 1 ? "Unsupported store protocol version: " + outcome.v : "Unrecognized store failure code"};
    return outcome;
}
