.pragma library

function usableRules(rules) {
    return rules.filter(rule => typeof rule?.pattern === "string" && rule.pattern.trim() !== "");
}

// The file's rules, or null when it is not a readable rules file, as while
// an editor is still writing it.
function parseRules(text) {
    try {
        const parsed = JSON.parse(text);
        return distinct(usableRules(Array.isArray(parsed?.rules) ? parsed.rules : []));
    } catch (error) {
        return null;
    }
}

function serialize(rules) {
    return JSON.stringify({ rules: rules }, null, 4) + "\n";
}

// Two rules are the same when all their fields are, in any order.
function ruleKey(rule) {
    return JSON.stringify(Object.keys(rule).sort().map(field => [field, rule[field]]));
}

// Identical rules are one rule: the first match decides, so a later copy never
// does anything. A rule is therefore known by its content.
function distinct(rules) {
    const keys = rules.map(ruleKey);
    return rules.filter((rule, i) => keys.indexOf(keys[i]) === i);
}

// Where the rule is now, or -1 when it was changed or removed.
function indexOf(rules, target) {
    const key = target ? ruleKey(target) : "";
    return rules.findIndex(rule => ruleKey(rule) === key);
}

// An edit turns the rule "from" into "to". Without "from" it adds a rule, and
// without "to" it removes one. Applying it to its own result changes nothing,
// so an edit whose save was not confirmed can be applied again.
function applyEdit(rules, edit) {
    const index = indexOf(rules, edit.from);
    if (!edit.to)
        return rules.filter((rule, i) => i !== index);
    if (index >= 0)
        return distinct(rules.map((rule, i) => i === index ? edit.to : rule));
    return indexOf(rules, edit.to) >= 0 ? rules : rules.concat([edit.to]);
}

function applyEdits(rules, edits) {
    return edits.reduce(applyEdit, rules);
}

// The edit for changing (or, without fields, removing) the target. A change of
// a rule that is gone adds the new one; a removal of it is null, nothing to do.
function editOf(rules, target, fields) {
    if (!fields && indexOf(rules, target) < 0)
        return null;
    return {
        from: target,
        to: fields ? Object.assign({}, target, fields) : null
    };
}
