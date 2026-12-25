.pragma library

const BYTES_PER_GB = 1000 * 1000 * 1000;

// Everything known about disks after one sample, keyed by exact mount path.
// The whole of it is replaced at once, so its maps always belong together.
function empty() {
    return freeze({percents: {}, availPercents: {}, usedGb: {}, availableGb: {}, sizeGb: {}, histories: {}});
}

function freeze(snapshot) {
    for (const name in snapshot)
        Object.freeze(snapshot[name]);
    for (const path in snapshot.histories)
        Object.freeze(snapshot.histories[path]);
    return Object.freeze(snapshot);
}

function isAmount(value) {
    return value === null || (typeof value === "string" && /^-?\d+$/.test(value));
}

function isRecord(mount) {
    return mount !== null && typeof mount === "object" && typeof mount.target === "string" && mount.target.startsWith("/")
        && isAmount(mount.size) && isAmount(mount.used) && isAmount(mount.available)
        && (mount.percent === null || Number.isInteger(mount.percent));
}

// New paths start with zeros so that their graph scrolls from the start.
function extendHistory(history, value, length) {
    return (history || new Array(length).fill(0)).concat([value]).slice(-length);
}

// The snapshot after `mounts`, or null if they are not a complete sample.
function next(previous, mounts, historyLength) {
    if (!Array.isArray(mounts) || mounts.length === 0 || !mounts.every(isRecord))
        return null;
    const snapshot = {percents: {}, availPercents: {}, usedGb: {}, availableGb: {}, sizeGb: {}, histories: {}};
    for (const mount of mounts) {
        const path = mount.target;
        const size = Number(mount.size);
        const available = Number(mount.available);
        snapshot.percents[path] = mount.percent || 0;
        snapshot.availPercents[path] = size > 0 ? Math.round(available / size * 100) : 0;
        snapshot.usedGb[path] = Number(mount.used) / BYTES_PER_GB;
        snapshot.availableGb[path] = available / BYTES_PER_GB;
        snapshot.sizeGb[path] = size / BYTES_PER_GB;
        snapshot.histories[path] = extendHistory(previous.histories[path], snapshot.percents[path], historyLength);
    }
    return freeze(snapshot);
}
