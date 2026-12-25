.pragma library

// Emoji corpus and usage rules. Rows come from user-edited JSON, so every row is
// admitted before it can reach search, categories or the results list.

function rejection(row) {
    if (row === null || typeof row !== "object" || Array.isArray(row))
        return "not an object";
    if (typeof row.emoji !== "string" || row.emoji === "")
        return "missing emoji";
    if (typeof row.name !== "string")
        return "missing name";
    if (typeof row.category !== "string")
        return "missing category";
    if (!Array.isArray(row.keywords) || !row.keywords.every(keyword => typeof keyword === "string"))
        return "invalid keywords";
    return "";
}

// {records, rejected}: copied valid rows, and how many rows failed per reason.
function admitCorpus(rows) {
    const rejected = {};
    const records = [];
    if (!Array.isArray(rows))
        return { records, rejected: { "not a list": 1 } };
    for (const row of rows) {
        const reason = rejection(row);
        if (reason)
            rejected[reason] = (rejected[reason] || 0) + 1;
        else
            records.push(Object.assign({}, row, { keywords: row.keywords.slice() }));
    }
    return { records, rejected };
}

function parseCorpus(text) {
    if (!text)
        return { records: [], rejected: {} };
    try {
        return admitCorpus(JSON.parse(text));
    } catch (error) {
        return { records: [], rejected: { "not JSON": 1 } };
    }
}

// Builtin first; a valid custom row replaces its builtin at the same position.
function mergeCorpora(builtin, custom) {
    const merged = new Map();
    for (const record of builtin.concat(custom))
        merged.set(record.emoji, record);
    return Array.from(merged.values());
}

function categoryCounts(emojis) {
    const counts = new Map();
    for (const emoji of emojis) {
        const category = emoji.category || "other";
        counts.set(category, (counts.get(category) || 0) + 1);
    }
    return Array.from(counts, ([name, count]) => ({ name, count }));
}

function usageNumber(value) {
    return typeof value === "number" && isFinite(value) && value > 0 ? value : 0;
}

function usageOf(counts, emoji) {
    const stored = Object.prototype.hasOwnProperty.call(counts, emoji) ? counts[emoji] : null;
    return { count: usageNumber(stored?.count), lastUsed: usageNumber(stored?.lastUsed) };
}

// Own keys only, on a map without a prototype: any text is an ordinary key.
function copyUsage(counts) {
    const copy = Object.create(null);
    for (const key of Object.keys(counts))
        copy[key] = counts[key];
    return copy;
}

function recordedUsage(counts, emoji, now) {
    const next = copyUsage(counts);
    next[emoji] = { count: usageOf(counts, emoji).count + 1, lastUsed: now };
    return next;
}
