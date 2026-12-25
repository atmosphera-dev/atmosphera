.pragma library

function createState() {
    return { pending: Object.create(null), active: null, delay: 0, retired: false };
}

function enqueue(state, effects) {
    if (state.retired)
        return;
    for (const effect of effects) {
        state.pending[effect.effectId] = {
            effectId: effect.effectId,
            version: effect.version,
            action: effect.action
        };
    }
}

function begin(state) {
    if (state.retired || state.active)
        return null;
    const effects = Object.values(state.pending);
    if (!effects.length)
        return null;
    state.active = effects;
    return effects;
}

function workerStatus(result) {
    try {
        const receipt = JSON.parse(result.stdout);
        if (result.success && receipt.status === "complete")
            return { status: "complete", detail: "" };
        if (result.exitCode === 2 && receipt.status === "invalid")
            return { status: "invalid", detail: receipt.error };
        if (receipt.status === "retry") {
            const failures = receipt.effects.filter(row => row.status === "retry");
            return { status: "retry", detail: receipt.error || failures.map(row => row.effectId + ": " + row.error).join("; ") };
        }
    } catch (error) {
        // A child that never produced a receipt is also eligible for retry.
    }
    return { status: "retry", detail: result.error || "Invalid worker receipt" };
}

function settle(state, attempt, result) {
    if (state.retired || state.active !== attempt)
        return null;
    state.active = null;
    const outcome = workerStatus(result);
    if (outcome.status === "retry") {
        // The longest wait also has to suit a server whose replies stay broken.
        state.delay = state.delay ? Math.min(state.delay * 2, 300000) : 1000;
    } else {
        for (const effect of attempt)
            delete state.pending[effect.effectId];
        state.delay = 0;
    }
    return outcome;
}

function retire(state) {
    state.retired = true;
    state.active = null;
    state.pending = Object.create(null);
}
