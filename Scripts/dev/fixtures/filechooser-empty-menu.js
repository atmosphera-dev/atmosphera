.import "../../../Modules/FileChooser/FileEmptyState.js" as Empty
.import "../../../Modules/FileChooser/FileMenuState.js" as Menu
.import "../../../Services/Files/FileBrowserState.js" as Browser

function build(root) {
    root.step(() => true, function() {
        var base = {status: "ready", count: 0, hiddenCount: 0, excludedCount: 0};
        function state(extra) { return Empty.state(Object.assign({}, base, extra)); }
        root.same("empty.states", [
            state({}), state({filter: "harbour"}), state({hiddenCount: 3}),
            state({hiddenCount: 3, showHidden: true}), state({count: 1}),
            state({foldersOnly: true, excludedCount: 5}),
            state({foldersOnly: true, excludedCount: 5, hiddenCount: 1}),
            state({status: "loading", filter: "harbour"}), state({arranging: true}),
            state({status: "error", unavailable: true, count: 5}),
            state({status: "loading", unavailable: true}), state({status: "error", count: 5}),
            state({status: "error"}), state({filter: "name", hiddenCount: 3})
        ], ["empty", "filtered", "hidden", "empty", "", "folders", "hidden",
            "", "", "unavailable", "", "", "empty", "filtered"]);
        root.same("empty.filters", [Empty.filterLabel("name", "save"), Empty.filterLabel("", "save"), Empty.filterLabel("", "")],
            ["name / save", "save", ""]);
        root.same("empty.recovery-label", [Empty.folderName("/a/b/"), Empty.folderName("/"), Empty.folderName("")], ["b", "/", "/"]);
        root.same("empty.reason-starts-sentence",
            ["you don't have permission", "it no longer exists", "I/O error", "", "not a folder"].map(Empty.reasonSentence),
            ["You don't have permission", "It no longer exists", "I/O error", "", "Not a folder"]);
        root.same("empty.announced-error", [["", "gone", "", false], ["", "gone", "2 left", true], ["", "gone", "", true], ["", "gone", "2 left", false], ["refused", "gone", "2 left", true]]
            .map(row => Empty.announcedError?.(...row)), ["gone", "2 left", "gone", "gone", "refused"]);
        root.same("empty.folder-availability", [
            Browser.folderUnavailable("error", "", "permission"),
            Browser.folderUnavailable("error", "/kept", "", 0, "navigation"),
            Browser.folderUnavailable("error", "/gone", "missing", 0, "health"),
            Browser.folderUnavailable("loading", "/gone", "missing", 0, "health"),
            Browser.folderUnavailable("error", "/kept", "permission", 0, "health"),
            Browser.folderUnavailable("error", "/kept", "permission", 3, "health"),
            Browser.folderUnavailable("error", "/kept", "permission", 0, "navigation"),
            Browser.folderUnavailable("error", "/gone", "missing", 3, "health")
        ], [true, false, true, false, true, false, false, false]);
        var options = {targets: 1, available: true, path: "/folder", sort: "size", view: "list", hidden: true, thumbnails: true};
        function rows(extra) { return Menu.entries(Object.assign({}, options, extra), key => key); }
        function keys(extra) { return rows(extra).map(row => row.key); }
        root.same("menu.file-order", keys({}), ["preview", "rename", "copy", "trash", "delete", "new", "refresh"]);
        root.same("menu.multiple", keys({targets: 3}), ["copy", "trash", "delete", "new", "refresh"]);
        root.same("menu.busy", keys({available: false}), ["preview", "copy", "refresh"]);
        root.same("menu.no-target", keys({targets: 0}), ["new", "refresh"]);
        root.same("menu.background", keys({background: true}), ["new", "copy", "hidden", "sort", "view", "refresh"]);
        root.same("menu.no-folder", keys({background: true, targets: 0, available: false, path: ""}), ["hidden", "sort", "view"]);
        var background = rows({background: true});
        root.same("menu.sort-and-layout-checks", [
            background.find(row => row.key === "hidden").checked,
            background.find(row => row.key === "sort").children.filter(row => row.checked).map(row => row.key),
            background.find(row => row.key === "view").children.filter(row => row.checked).map(row => row.key)
        ], [true, ["sort-size"], ["view-list", "thumbnails"]]);
    });
}
