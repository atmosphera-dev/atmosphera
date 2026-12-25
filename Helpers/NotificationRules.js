.pragma library

function usableRules(rules) {
    return rules.filter(rule => typeof rule?.pattern === "string" && rule.pattern.trim() !== "");
}

// The file's rules, or null when it is not a readable rules file, as while
// an editor is still writing it.
function parseRules(text) {
    try {
        const parsed = JSON.parse(text);
        return usableRules(Array.isArray(parsed?.rules) ? parsed.rules : []);
    } catch (error) {
        return null;
    }
}
