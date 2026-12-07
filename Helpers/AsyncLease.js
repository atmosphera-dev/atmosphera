.pragma library

// Each service creates its own owner. Endpoints and specs are immutable
// snapshots with semantic keys; adapters must never consult current selection
// when settling a ticket. An unavailable endpoint is not proof of destruction.
// Acquire settles with ("held", token), ("gone", reason) or ("unknown", error).
// Release settles with ("gone") or ("unknown", error). A provisional acquire
// may return a withdraw function, but must still provide terminal observation.
function create(adapter) {
    let endpoint = null;
    let wanted = null;
    let retired = false;
    let generation = 0;
    let nextTicket = 0;
    let blocked = -1;
    let slot = null;
    let error = "";
    let pumping = false;
    let dirty = false;

    function key(value) {
        return value === null ? null : value.key;
    }

    function state() {
        return {
            phase: slot ? slot.phase : retired ? "retired" : "idle",
            ticket: slot ? slot.ticket : null,
            endpoint: slot ? slot.endpoint : null,
            wanted: wanted !== null,
            current: slot !== null && isCurrent(slot),
            error: error
        };
    }

    function isCurrent(operation) {
        return !retired && wanted !== null && operation.generation === generation;
    }

    function update(newEndpoint, spec) {
        if (retired || (key(endpoint) === key(newEndpoint) && key(wanted) === key(spec)))
            return;
        endpoint = newEndpoint;
        wanted = spec;
        generation++;
        if (!slot)
            error = "";
        reconcile();
    }

    function setEndpoint(newEndpoint) {
        update(newEndpoint, wanted);
    }

    function setWanted(spec) {
        update(endpoint, spec);
    }

    function settleGone(operation, issue) {
        if (isCurrent(operation) && operation.phase !== "releasing") {
            blocked = generation;
            error = issue || "Current lease was lost";
        }
        slot = null;
        reconcile();
    }

    // The adapter must first verify proof against the original endpoint or
    // exact child. A stale notification can never settle a replacement.
    function resourceGone(ticket, proof) {
        if (slot && slot.ticket === ticket && proof)
            settleGone(slot, proof);
    }

    function settleUncertain(operation, issue) {
        operation.phase = "uncertain";
        error = issue || "Lease outcome is unknown";
        reconcile();
    }

    function start() {
        const operation = {
            ticket: ++nextTicket, generation: generation, endpoint: endpoint,
            phase: "pending", withdraw: null, token: null
        };
        const spec = wanted;
        slot = operation;
        error = "";
        function acquired(outcome, value) {
            if (slot !== operation || operation.phase !== "pending")
                return;
            if (outcome === "held") {
                operation.token = value;
                operation.phase = "held";
                reconcile();
            } else if (outcome === "gone") {
                settleGone(operation, value);
            } else {
                settleUncertain(operation, value);
            }
        }
        try {
            operation.withdraw = adapter.acquire(operation.ticket, operation.endpoint, spec, acquired);
        } catch (failure) {
            acquired("unknown", String(failure));
        }
    }

    function release(operation) {
        operation.phase = "releasing";
        function released(outcome, issue) {
            if (slot !== operation || operation.phase !== "releasing")
                return;
            if (outcome === "gone")
                settleGone(operation, "");
            else
                settleUncertain(operation, issue);
        }
        try {
            adapter.release(operation.ticket, operation.endpoint, operation.token, released);
        } catch (failure) {
            released("unknown", String(failure));
        }
    }

    function withdraw(operation) {
        const stop = operation.withdraw;
        operation.withdraw = null;
        try {
            stop();
        } catch (failure) {
            // Still observe the acquire; it may produce a releasable child.
            error = String(failure);
        }
    }

    function step() {
        if (!slot) {
            if (!retired && endpoint !== null && wanted !== null && blocked !== generation)
                start();
        } else if (!isCurrent(slot)) {
            if (slot.phase === "held")
                release(slot);
            else if (slot.phase === "pending" && slot.withdraw)
                withdraw(slot);
        }
    }

    function reconcile() {
        dirty = true;
        if (pumping)
            return;
        pumping = true;
        try {
            do {
                dirty = false;
                step();
                if (!dirty && adapter.changed)
                    adapter.changed(state());
            } while (dirty);
        } finally {
            pumping = false;
        }
    }

    // Only the backend policy calls this, after a definitive loss/refusal.
    // Unknown outcomes retain their slot and are never retried by this method.
    function retry() {
        if (retired || slot || blocked !== generation)
            return;
        blocked = -1;
        reconcile();
    }

    function retire() {
        if (retired)
            return;
        retired = true;
        wanted = null;
        reconcile();
    }

    return { update, setEndpoint, setWanted, resourceGone, state, retry, retire };
}
