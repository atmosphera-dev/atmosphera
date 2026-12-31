.import "../../../Modules/FileChooser/FilePreviewLayout.js" as Preview
.import "../../../Modules/FileChooser/FileChooserLayout.js" as Chooser

function build(root) {
    root.step(() => true, function() {
        root.same("preview-layout.retain-active-view", [
            Chooser.retainsView(true, false, "grid", "grid"),
            Chooser.retainsView(false, true, "grid", "grid"),
            Chooser.retainsView(false, true, "list", "grid"),
            Chooser.retainsView(false, false, "grid", "grid")
        ], [true, true, false, false]);
        var item = {name: "Coast.png", size: 20, modified: 1000};
        root.same("preview-layout.close-intents", ["navigation", "filter", "create"].map(reason => Preview.closesFor(reason, item)), [true, true, true]);
        root.same("preview-layout.keep-live-row", ["sort", "hidden", "listing"].map(reason => Preview.closesFor(reason, item)), [false, false, false]);
        root.same("preview-layout.close-missing", Preview.closesFor("listing", null), true);
        root.same("preview-layout.returns-focus", ["navigation", "listing", "filter", "create"].map(reason => Preview.returnsFocus?.(reason)), [true, true, false, false]);
        root.same("preview-layout.ends", [-1, 0, 1, 2].map(index => Preview.neighbors(index, 3)),
                  [{previous: false, next: false}, {previous: false, next: true}, {previous: true, next: true}, {previous: true, next: false}]);
        root.same("preview-layout.single", Preview.neighbors(0, 1), {previous: false, next: false});
        var tr = (key, args) => args ? args.extension + " file" : key;
        root.same("preview-layout.type", Preview.typeLabel(item, name => name.split(".").pop(), tr), "PNG file");
        root.same("preview-layout.folder-type", Preview.typeLabel({directory: true}, () => "", tr), "widgets.file-picker.folder");
        root.same("preview-layout.no-extension", Preview.typeLabel(item, () => "", tr), "");
        root.same("preview-layout.absent", [Preview.typeLabel(null, () => "", tr), Preview.details(null, "", null, () => "", () => "")], ["", ""]);
        var size = n => typeof n === "number" ? n + " B" : "", date = n => n === undefined ? "" : "date " + n;
        root.same("preview-layout.details", Preview.details(item, "PNG file", {width: 1800, height: 1200}, size, date),
                  "PNG file, 1800 x 1200, 20 B, date 1000");
        root.same("preview-layout.unknown-facts", Preview.details({}, "Unknown", {width: 0, height: NaN}, size, date), "Unknown");
        root.same("preview-layout.no-type-details", Preview.details(item, "", null, size, date), "20 B, date 1000");
        root.same("preview-layout.folder-details", Preview.details({directory: true, size: 4096}, "Folder", null, size, date), "Folder");
    });
}
