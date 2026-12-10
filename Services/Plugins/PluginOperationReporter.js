.pragma library
.import "PluginStoreOutcome.js" as Store

let nextId = 0;
const reportable = Store.failureCodes.concat([
    "worker-launch", "worker-crash", "protocol-malformed", "protocol-unknown",
    "not-found", "busy", "retired", "runtime", "cancelled", "already-installed",
    "incompatible-atmosphera", "incompatible-noctalia", "checksum-mismatch"
]);

function outcomeMessage(code) {
    if (code === "ok" || code === "unchanged")
        return "";
    return "panels.plugins.store-" + (reportable.includes(code) ? code : "internal");
}

function redactDetail(detail) {
    return String(detail ?? "")
        .replace(/((?:[a-z][a-z0-9+.-]*:\/\/))[^\s/]+@/gi, "$1[redacted]@")
        .replace(/(\b(?:[a-z][a-z0-9+.-]*:\/\/)[^\s?#"<>]+)[?#](?:="(?:\\.|[^"\\\r\n])*"?|='(?:\\.|[^'\\\r\n])*'?|[^\s"<>])*/gi, "$1?[redacted]")
        .replace(/\b((?:proxy-)?authorization|cookie|set-cookie):[^\r\n]*/gi, "$1: [redacted]")
        .replace(/\b((?:access[_-]?)?token|password|passwd|secret|api[_-]?key)(\s*[=:]\s*)[^\s,;]+/gi, "$1$2[redacted]")
        .replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/g, " ")
        .slice(0, 2048);
}

function begin(kind, plugin, log) {
    const id = ++nextId;
    const prefix = "id=" + id + " operation=" + kind + " plugin=" + redactDetail(plugin);
    log("info", prefix + " phase=start");
    return {id, prefix, log, presentation: null, outcomes: []};
}

function replacementOutcome(result, phase) {
    if (result.outcome)
        return result.outcome;
    const codes = new Map([["plugin-replacement-in-progress", "busy"], ["plugin-retired", "retired"]]);
    return {ok: result.status === "completed" || result.status === "unchanged",
            code: result.status === "completed" ? "ok" : result.status === "unchanged" ? "unchanged"
                : result.status === "cancelled" ? "cancelled" : codes.get(result.error?.code) || "runtime",
            phase, detail: result.status === "cancelled" ? "" : result.error?.code || ""};
}

// Only the reporter reads detail. Related receipts (for example a recovered
// activation) retain diagnostics without issuing additional terminal logs.
function presentation(outcome) {
    const params = outcome.code.startsWith("incompatible-") ? {plugin: outcome.plugin, version: outcome.version} : {};
    return {messageKey: outcomeMessage(outcome.code), params};
}

function publicResult(status, presentation) {
    return {status, presentation};
}

function report(operation, outcome, related = []) {
    if (operation.presentation)
        return operation.presentation;

    operation.presentation = presentation(outcome);
    const entries = [outcome].concat(operation.outcomes, related);
    const warnings = entries.map(entry => entry.warning).filter(Boolean);
    const diagnostics = Array.from(new Set(warnings.concat(entries))).filter(entry => entry.detail)
        .map(entry => `${entry.phase}/${entry.code}: ${entry.detail}`).join("; ");
    const detail = redactDetail(diagnostics);
    const level = !outcome.ok && outcome.code !== "cancelled" ? "error" : detail ? "warning" : "info";
    operation.log(level, operation.prefix + " phase=" + outcome.phase + " code=" + outcome.code + (detail ? " detail=" + detail : ""));
    return operation.presentation;
}

function batchSummary(statuses) {
    const summary = {updated: 0, failed: 0, unchanged: 0};
    for (const status of statuses) {
        if (status === "completed")
            ++summary.updated;
        else if (status === "unchanged" || status === "cancelled")
            ++summary.unchanged;
        else
            ++summary.failed;
    }
    return summary;
}
