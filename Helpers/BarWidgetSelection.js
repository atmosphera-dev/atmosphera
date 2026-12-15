.pragma library

// Carry the position in the effective Settings list through render filtering.
function projectValidWidgets(rawWidgets, isValidFn) {
    var rows = [];
    for (var i = 0; i < (rawWidgets?.length ?? 0); ++i) {
        var id = rawWidgets[i]?.id;
        if (typeof id === "string" && id && isValidFn(id))
            rows.push({id: id, sourceIndex: i});
    }
    return rows;
}

function mappingKey(rows) {
    return JSON.stringify(rows.map(function (row) { return [row.id, row.sourceIndex]; }));
}

function resolveVisualIndex(props) {
    var visualIndex = props?.visualWidgetIndex;
    return Number.isSafeInteger(visualIndex) && visualIndex >= 0 ? visualIndex : (props?.sectionWidgetIndex ?? 0);
}
