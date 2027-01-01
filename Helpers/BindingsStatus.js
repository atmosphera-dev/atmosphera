.pragma library

// What people are told about their keyboard shortcuts. The functions return keys of
// translations, or "" if there is nothing to say.

// status: BindingsService.status. slow: a step takes longer than it should.
function message(status, slow) {
    if (status.state === "Stopped")
        return status.stage === "setup-save" ? "bindings.status.setup-failed" : "bindings.status.failed";
    if (status.state !== "Idle")
        return slow ? "bindings.status.slow" : "bindings.status.running";
    return status.applied === false ? "bindings.status.unapplied" : "";
}

// The reason in plain words. "" means that the error speaks for itself, because it
// comes from a program that the shortcuts need.
function reason(stage, error) {
    if (!error)
        return "";
    if (/keyd layer is not writable/i.test(error))
        return "bindings.reason.keyd";
    if (error.startsWith("setup-wallpaper-"))
        return "bindings.reason.wallpaper";
    if (stage === "save" || stage === "setup-save")
        return "bindings.reason.unsaved";
    if (/^systemd job |^Job for |xremap (did not|start did not|stop did not|failed)/.test(error))
        return "bindings.reason.service";
    if (/^(Child failed|Worker failed|Could not (create|construct) |Empty child|Startup |Deployment child|Session (generation|preparation)|Concurrent |Unsupported |Bindings request)|\bhandoff\b|\bniri peer\b/.test(error))
        return "bindings.reason.unexpected";
    return "";
}
