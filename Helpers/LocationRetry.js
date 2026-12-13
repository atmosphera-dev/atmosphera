.pragma library

function allowed(retry, now) {
    return !retry.blocked && now >= retry.nextAt;
}

function failed(retry, status, now) {
    const failures = retry.failures + 1;
    const delay = Math.min(30 * 60, 40 * Math.pow(2, Math.min(failures - 1, 6)));
    return {blocked: status === 403, nextAt: now + delay, failures: failures};
}

function initial() {
    return {blocked: false, nextAt: 0, failures: 0};
}
