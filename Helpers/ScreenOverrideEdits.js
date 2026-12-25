.pragma library

// List edits for one monitor's record in bar.screenOverrides. A monitor has a
// record only while it differs from the bar settings of all monitors.
function setField(rows, name, field, value) {
    var index = rows.findIndex(function (row) { return row.name === name; });
    if (index !== -1)
        return [{op: "set", index: index, field: field, value: value}];
    var row = Object.create(null);
    row.name = name;
    row[field] = value;
    return [{op: "insert", index: rows.length, value: row}];
}

// Without a field, or when nothing else is left, the whole record goes.
function clearField(rows, name, field) {
    var index = rows.findIndex(function (row) { return row.name === name; });
    if (index === -1)
        return [];
    var others = Object.keys(rows[index]).filter(function (key) {
        return key !== field && key !== "name";
    });
    return [!field || others.length === 0 ? {op: "remove", index: index} : {op: "unset", index: index, field: field}];
}
