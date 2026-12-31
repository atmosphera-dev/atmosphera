.pragma library

// Ordering and applicability only; the consumer dispatches the existing intents.
function entries(options, translate) {
    function action(key, label) {
        return {key: key, name: translate("widgets.file-picker." + label)};
    }
    var rows = [];
    if (!options.background && options.targets > 0) {
        if (options.targets === 1) {
            rows.push({key: "preview", name: translate("bar.clock.preview")});
            if (options.available)
                rows.push(action("rename", "rename"));
        }
        rows.push(action("copy", "copy-path"));
        if (options.available)
            rows.push(action("trash", "move-to-trash"), action("delete", "delete-permanently"));
    }
    if (options.available)
        rows.push(action("new", "new-folder"));
    if (options.background) {
        if (options.path)
            rows.push(action("copy", "copy-path"));
        rows.push({key: "hidden", name: translate("widgets.file-picker.show-hidden"), checked: options.hidden});
        rows.push({
            key: "sort", name: translate("widgets.file-picker.sort-by"),
            children: ["name", "size", "type", "modified"].map(key => ({
                key: "sort-" + key, name: translate("widgets.file-picker." + key), checked: options.sort === key
            })).concat([{key: "reverse", name: translate("widgets.file-picker.reverse-sort"), checked: options.reverse}])
        });
        rows.push({
            key: "view", name: translate("widgets.file-picker.view"),
            children: ["grid", "compact", "list"].map(key => ({
                key: "view-" + key, name: translate("widgets.file-picker." + key + "-view"), checked: options.view === key
            })).concat([{key: "thumbnails", name: translate("widgets.file-picker.thumbnails"), checked: options.thumbnails}])
        });
    }
    if (options.path)
        rows.push(action("refresh", "refresh"));
    return rows;
}
