.pragma library

function shouldReportReloadFailure(state, errorText, nowMs, dedupeWindowMs = 1500) {
    if (state && state.errorText === errorText) {
        const elapsed = nowMs - state.reportedAtMs;
        if (elapsed >= 0 && elapsed < dedupeWindowMs)
            return { report: false, nextState: state };
    }
    return { report: true, nextState: { errorText, reportedAtMs: nowMs } };
}
