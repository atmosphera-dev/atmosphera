.pragma library
.import "EmojiData.js" as EmojiData

// Emoji usage history: what a stored file means, and how uses recorded before it
// was read join it. EmojiService owns the reads and writes.

// Unreadable content counts as no history, as it always has.
function parse(text) {
    try {
        const stored = JSON.parse(text);
        if (stored !== null && typeof stored === "object" && !Array.isArray(stored))
            return EmojiData.copyUsage(stored);
    } catch (error) {
        // Not JSON: start over.
    }
    return EmojiData.copyUsage({});
}

// uses: [{emoji, at}] in the order they were recorded.
function replay(base, uses) {
    return uses.reduce((counts, use) => EmojiData.recordedUsage(counts, use.emoji, use.at), base);
}
