.pragma library

const CPU_FIELDS = ["user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal", "guest", "guestNice"];
// The kernel already counts guest time in user, and guestNice in nice.
const CPU_TIME = ["user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal"];

// One "cpu" line of /proc/stat. Older kernels print fewer columns.
function parseCpuLine(line) {
    const parts = line.trim().split(/\s+/);
    const stats = {};
    CPU_FIELDS.forEach((field, index) => {
        const value = Number(parts[index + 1]);
        stats[field] = Number.isFinite(value) && value >= 0 ? value : 0;
    });
    return stats;
}

// Percent busy between two readings, with one decimal, or -1 if they do not tell.
function cpuUsage(previous, current) {
    if (!previous || !current)
        return -1;
    const total = CPU_TIME.reduce((sum, field) => sum + current[field] - previous[field], 0);
    const idle = current.idle + current.iowait - previous.idle - previous.iowait;
    // Some counters can step back a little, and all of them do after a reset.
    if (total <= 0 || idle < 0 || idle > total)
        return -1;
    return ((total - idle) / total * 100).toFixed(1);
}

// A short speed for narrow bars: at most two digits, or 0.1 to 0.9.
function compactSpeed(bytesPerSecond) {
    if (!(bytesPerSecond > 0) || !Number.isFinite(bytesPerSecond))
        return "0";
    const units = ["", "K", "M", "G"];
    let value = bytesPerSecond;
    let unit = 0;
    // Three digits do not fit, so 100K is shown as 0.1M.
    while (unit < units.length - 1 && Math.round(value) >= 100) {
        value /= 1000;
        unit++;
    }
    if (unit === 0)
        return String(Math.max(1, Math.round(value)));
    const text = value < 1 ? value.toFixed(1).replace(".0", "") : String(Math.round(value));
    return text + units[unit];
}
