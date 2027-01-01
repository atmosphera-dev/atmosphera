.pragma library

// What Settings > About shows of fastfetch's JSON result
const MISSING = "N/A";
const GIB = 1024 * 1024 * 1024;
const GB = 1000 * 1000 * 1000;

function size(bytes, unit, name) {
    return Number.isFinite(bytes) ? (bytes / unit).toFixed(1) + " " + name : MISSING;
}

function usage(used, total, unit, name) {
    return Number.isFinite(used) || Number.isFinite(total) ? size(used, unit, name) + " / " + size(total, unit, name) : MISSING;
}

// From 2.70 on, fastfetch leaves a disk's used bytes out.
function usedBytes(bytes) {
    if (Number.isFinite(bytes.used))
        return bytes.used;
    return Number.isFinite(bytes.total) && Number.isFinite(bytes.free) ? bytes.total - bytes.free : undefined;
}

function memoryText(memory) {
    return usage(memory?.used, memory?.total, GIB, "GiB");
}

function rootDiskText(disks) {
    const disk = Array.isArray(disks) ? disks.find(row => row.mountpoint === "/") : undefined;
    if (!disk?.bytes)
        return MISSING;
    const text = usage(usedBytes(disk.bytes), disk.bytes.total, GB, "GB");
    return disk.filesystem && text !== MISSING ? text + " (" + disk.filesystem + ")" : text;
}
