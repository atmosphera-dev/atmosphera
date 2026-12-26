.pragma library

// Enabled session actions without a shortcut of their own answer to 1, 2, 3 ... in
// the order they are shown. Disabled ones have no number.
function numbers(rows, list) {
    var count = 0;
    return rows.map(function (row) {
        var offered = list.options.some(function (option) { return option.id === row[list.key]; });
        if (!offered)
            return null;
        return row.enabled === true ? String(++count) : "";
    });
}

// The saved rows after these edits, each with the index it had before (-1: new)
function applied(saved, edits) {
    var rows = [];
    for (var i = 0; i < saved.length; ++i)
        rows.push({before: i, fields: Object.assign({}, saved[i]), keybindSet: false});
    edits.forEach(function (edit) {
        if (edit.op === "insert")
            rows.splice(edit.index, 0, {before: -1, fields: Object.assign({}, edit.value), keybindSet: true});
        else if (edit.op === "move")
            rows.splice(edit.to, 0, rows.splice(edit.index, 1)[0]);
        else if (edit.op === "set") {
            rows[edit.index].fields[edit.field] = edit.value;
            rows[edit.index].keybindSet = rows[edit.index].keybindSet || edit.field === "keybind";
        }
    });
    return rows;
}

// Adds the numbers that these edits change. Other shortcuts stay as they are saved.
function renumbered(saved, list, edits) {
    var rows = applied(saved, edits);
    var before = numbers(Array.from(saved), list);
    var after = numbers(rows.map(function (row) { return row.fields; }), list);
    var added = [];
    rows.forEach(function (row, index) {
        var keybind = row.fields.keybind || "";
        if (after[index] === null || !/^\d*$/.test(keybind) || keybind === after[index])
            return;
        if (row.keybindSet || before[row.before] !== after[index])
            added.push({op: "set", index: index, field: "keybind", value: after[index]});
    });
    return edits.concat(added);
}
