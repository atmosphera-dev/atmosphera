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

function serialize(rules) {
    return JSON.stringify({ rules: rules }, null, 4) + "\n";
}

// Two rules are the same when all their fields are, in any order.
function ruleKey(rule) {
    return JSON.stringify(Object.keys(rule).sort().map(field => [field, rule[field]]));
}

// Rules have no IDs in the file. One is known by its content and by how many
// equal rules stand before it.
function identify(rules, index) {
    const key = ruleKey(rules[index]);
    return {
        rule: rules[index],
        occurrence: rules.slice(0, index).filter(rule => ruleKey(rule) === key).length
    };
}

function rows(rules) {
    return rules.map((rule, index) => identify(rules, index));
}

// Where the identified rule is now, or -1 when it was changed or removed.
function indexOf(rules, target) {
    if (!target)
        return -1;
    const key = ruleKey(target.rule);
    let before = target.occurrence;
    return rules.findIndex(rule => ruleKey(rule) === key && before-- === 0);
}

// An edit turns the rule identified by "from" into "to". Without "from" it adds
// a rule, without "to" it removes one. "occurrence" identifies "to" afterwards.
function applyEdit(rules, edit) {
    const index = indexOf(rules, edit.from);
    if (!edit.to)
        return rules.filter((rule, i) => i !== index);
    if (index >= 0)
        return rules.map((rule, i) => i === index ? edit.to : rule);
    const key = ruleKey(edit.to);
    return rules.some(rule => ruleKey(rule) === key) ? rules : rules.concat([edit.to]);
}

// The edit for changing (or, without fields, removing) the target. When the
// target is gone a change becomes a new rule, and a removal is null: nothing to do.
function editOf(rules, target, fields) {
    const index = indexOf(rules, target);
    if (!fields && index < 0)
        return null;
    const edit = {
        from: index < 0 ? null : target,
        to: fields ? Object.assign({}, target?.rule, fields) : null,
        occurrence: 0
    };
    if (index >= 0 && edit.to)
        edit.occurrence = identify(applyEdit(rules, edit), index).occurrence;
    return edit;
}

// Successive edits of one rule become one, so that a file without the original
// gets the final rule only.
function netEdits(edits) {
    return edits.reduce((net, edit) => {
        const earlier = !edit.from ? -1 : net.findIndex(other => other.to && ruleKey(other.to) === ruleKey(edit.from.rule) && other.occurrence === edit.from.occurrence);
        if (earlier < 0)
            return net.concat([edit]);
        return net.map((other, i) => i === earlier ? { from: other.from, to: edit.to, occurrence: edit.occurrence } : other);
    }, []);
}

function applyEdits(rules, edits) {
    return netEdits(edits).reduce(applyEdit, rules);
}
