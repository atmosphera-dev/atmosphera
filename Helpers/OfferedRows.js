.pragma library

// Rows a page offers over a saved list, such as cards or session actions.
//   list.key      the field of a saved row that names what it is
//   list.options  what the page offers: [{id, text, required}]
//   list.blank    the other fields of a row that is saved for the first time
//   list.complete optional (saved, list, edits) => edits, for fields that follow from others
// Saved rows the page doesn't offer are never shown and never changed.

// Saved rows in their order, then what the list doesn't have. That is off: nothing
// that reads the list shows it. A required row that is off can be switched on again.
function shown(saved, list) {
    var rows = [];
    var counts = Object.create(null);
    for (var i = 0; i < saved.length; ++i) {
        var id = saved[i][list.key];
        var option = list.options.find(function (candidate) { return candidate.id === id; });
        if (!option)
            continue;
        var nth = counts[id] || 0;
        counts[id] = nth + 1;
        rows.push(Object.assign({}, saved[i], {
            id: id, text: option.text, enabled: saved[i].enabled === true,
            required: option.required === true && saved[i].enabled === true, nth: nth, savedIndex: i
        }));
    }
    list.options.forEach(function (option) {
        if (!counts[option.id])
            rows.push(Object.assign({}, list.blank, {
                id: option.id, text: option.text, enabled: false, required: false, nth: 0, savedIndex: -1
            }));
    });
    return rows;
}

// Rows that can't show at the moment, whatever is saved for them
function withheld(rows, ids) {
    return rows.map(function (row) {
        return ids.indexOf(row.id) === -1 ? row : Object.assign({}, row, {enabled: false});
    });
}

// Where a shown row is saved now, or -1
function position(saved, list, row) {
    var left = row.nth;
    for (var i = 0; i < saved.length; ++i)
        if (saved[i][list.key] === row.id && left-- === 0)
            return i;
    return -1;
}

function newRow(list, row, fields) {
    var value = Object.create(null);
    value[list.key] = row.id;
    return Object.assign(value, list.blank, fields);
}

// These return the edits for the rows as they are saved now, or null when the row is gone.
function fieldEdits(saved, list, row, fields) {
    var at = position(saved, list, row);
    if (at === -1)
        return row.savedIndex === -1 ? [{op: "insert", index: saved.length, value: newRow(list, row, fields)}] : null;
    return Object.keys(fields).filter(function (field) {
        return saved[at][field] !== fields[field];
    }).map(function (field) {
        return {op: "set", index: at, field: field, value: fields[field]};
    });
}

// The other value of the one saved now, which an earlier click may have changed since
// the page showed it. A required row that is on stays on.
function toggleEdits(saved, list, row, field) {
    var at = position(saved, list, row);
    var value = (at === -1 ? undefined : saved[at][field]) ?? list.blank[field];
    var required = list.options.some(function (option) { return option.id === row.id && option.required === true; });
    if (field === "enabled" && value === true && required)
        return [];
    var fields = {};
    fields[field] = value !== true;
    return fieldEdits(saved, list, row, fields);
}

function orderEdits(saved, list, rows, from, to) {
    if (from === to || !rows[from] || !rows[to])
        return [];
    var at = rows.map(function (row) { return position(saved, list, row); });
    if ([from, to].some(function (index) { return at[index] === -1 && rows[index].savedIndex !== -1; }))
        return null;
    if (at[from] === -1 && at[to] !== -1)
        return [{op: "insert", index: at[to], value: newRow(list, rows[from], {})}];
    var edits = [];
    // Below a row the list doesn't have: only rows it has can have an order.
    if (at[to] === -1)
        for (var i = 0; i <= Math.max(from, to); ++i)
            if (at[i] === -1 && rows[i].savedIndex === -1) {
                at[i] = saved.length + edits.length;
                edits.push({op: "insert", index: at[i], value: newRow(list, rows[i], {})});
            }
    return edits.concat([{op: "move", index: at[from], to: at[to]}]);
}

// The edits are worked out at their turn, so quick changes all count. They live here
// and not in the page, which may be gone by then.
function submit(editor, list, compose, refused) {
    if (!editor) {
        refused("settings-owner");
        return false;
    }
    return editor.submit(function (saved) {
        var edits = compose(saved);
        return edits && edits.length && list.complete ? list.complete(saved, list, edits) : edits;
    }, function (result) {
        editor.detach();
        if (result.status === "failed")
            refused(result.error?.code || "list-edit-conflict");
    });
}

function change(editor, list, row, fields, refused) {
    return submit(editor, list, function (saved) { return fieldEdits(saved, list, row, fields); }, refused);
}

function toggle(editor, list, row, field, refused) {
    return submit(editor, list, function (saved) { return toggleEdits(saved, list, row, field); }, refused);
}

function reorder(editor, list, rows, from, to, refused) {
    return submit(editor, list, function (saved) { return orderEdits(saved, list, rows, from, to); }, refused);
}
