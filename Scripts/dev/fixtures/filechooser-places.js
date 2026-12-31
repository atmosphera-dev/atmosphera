.import "../../../Modules/FileChooser/FilePlaceLayout.js" as PlaceLayout

// Places edits are explicit actions, independent of accepting the chooser.
function build(root, Paths, Places) {
    var b, s, prettyAccepted = false, favorite = root.aux + "/escaped/hash#name";
    root.step(() => true, function() {
        var listed = [{path: "/"}, {path: "/home/test"}, {path: "/home/test/Pictures"},
                      {path: "/home/test/Pictures/Coast"}, {path: "/home/test/Pictures/Coast"}];
        root.same("place-layout.current-deepest", PlaceLayout.currentPlace("/home/test/Pictures/Coast/sub", listed), 3);
        root.same("place-layout.current-exact-one", PlaceLayout.currentPlace("/home/test/Pictures/Coast", listed), 3);
        root.same("place-layout.current-components", PlaceLayout.currentPlace("/home/testing", listed), 0);
        root.same("place-layout.current-root", PlaceLayout.currentPlace("/", listed), 0);
        root.same("place-layout.current-trailing", PlaceLayout.currentPlace("/home/test/Pictures/", listed), 2);
        root.same("place-layout.current-none", PlaceLayout.currentPlace("/outside", listed.slice(1)), -1);
        root.same("place-layout.current-unmounted", PlaceLayout.currentPlace("/home/test", [{path: ""}, listed[1]]), 1);
        root.same("place-layout.current-byte-location", PlaceLayout.currentPlace("file:///home/test/Pictures/bad%FF", listed), 2);
        root.same("place-layout.recent-location-identity", PlaceLayout.recentPlaces(
            [{path: "file:///home/test/Pictures"}, {path: "file:///bad%FF"}, {path: "file:///bad%FF"}], listed).map(p => p.path), ["file:///bad%FF"]);
        var recent = [{path: "/home/test/"}, {path: "/a"}, {path: "/a/"}, {path: "/a/sub"}, {path: "/b"}];
        root.same("place-layout.recent-filter", PlaceLayout.recentPlaces(recent, listed).map(p => p.path), ["/a", "/a/sub", "/b"]);
        root.same("place-layout.recent-no-mutation", recent.length, 5);
        var standard = [{kind: "standard", xdg: "PICTURES"}, {kind: "bookmark"}, {kind: "home"},
                        {kind: "standard", xdg: "DOCUMENTS"}, {kind: "standard", xdg: "DESKTOP"}, {kind: "standard", xdg: "DOWNLOAD"}];
        root.same("place-layout.standard-order", PlaceLayout.standardPlaces(standard).map(p => p.xdg || p.kind),
                  ["home", "DESKTOP", "DOWNLOAD", "DOCUMENTS", "PICTURES"]);
        root.same("place-layout.standard-icons",
                  [{kind: "home"}].concat(["DESKTOP", "DOWNLOAD", "DOCUMENTS", "PICTURES", "MUSIC", "VIDEOS", "TEMPLATES", "PUBLICSHARE", "UNKNOWN"].map(xdg => ({xdg: xdg}))).map(PlaceLayout.standardIconName),
                  ["filepickerHome", "deviceDesktop", "download", "filepickerFileText", "filepickerPhoto",
                   "filepickerMusic", "filepickerVideo", "copy", "world", "filepickerFolder"]);
        var rows = [{path: "/a", y: 0, height: 30}, {path: "/b", y: 34, height: 30}, {path: "/c", y: 68, height: 30}];
        root.same("place-layout.drag-up", PlaceLayout.favoriteLanding(rows, "/c", 50, 2, 100, 98),
                  {valid: true, before: "/a", index: 0, changed: true});
        root.same("place-layout.drag-down", PlaceLayout.favoriteLanding(rows, "/a", 50, 98, 100, 98),
                  {valid: true, before: null, index: 3, changed: true});
        root.same("place-layout.drag-middle", PlaceLayout.favoriteLanding(rows, "/a", 50, 70, 100, 98).before, "/c");
        root.same("place-layout.drag-same-slot", PlaceLayout.favoriteLanding(rows, "/b", 50, 40, 100, 98).changed, false);
        root.same("place-layout.drag-outside", [-1, 101].map(x => PlaceLayout.favoriteLanding(rows, "/a", x, 20, 100, 98).valid), [false, false]);
        root.same("place-layout.drag-outside-y", [-1, 99].map(y => PlaceLayout.favoriteLanding(rows, "/a", 50, y, 100, 98).valid), [false, false]);
        root.same("place-layout.drag-missing-source", PlaceLayout.favoriteLanding(rows, "/gone", 50, 20, 100, 98).valid, false);
        root.same("place-layout.drag-no-mutation", rows.map(p => p.path), ["/a", "/b", "/c"]);
        root.same("place-layout.drag-threshold", [PlaceLayout.dragThreshold({x: 0, y: 0}, {x: 3, y: 4}, 5),
                  PlaceLayout.dragThreshold({x: 0, y: 0}, {x: 3, y: 3}, 5)], [true, false]);
    });
    root.step(() => true, function() {
        root.report("places.editable-owner", typeof Places.addFavorite === "function", null);
        if (typeof Places.addFavorite === "function") {
            var watching = true;
            Places.editingChanged.connect(function() {
                if (watching && !Places.editing) {
                    watching = false;
                    root.report("places.favorite-edit-completes-at-consumer", Places.favorites.some(p => p.path === favorite), Places.favorites);
                }
            });
            Places.addFavorite(favorite);
        }
        root.createRequest("open", {current_folder: Paths.encodeBytePath(root.base).bytes, multiple: true}, "unit.places");
    });
    root.step(() => root.requestReady() && !Places.loading, function() {
        if (typeof Places.addFavorite === "function") {
            root.report("places.favorite-add", Places.favorites.some(p => p.path === favorite), Places.favorites);
            Places.moveFavorite(favorite, -1);
        }
        b = root.request.browser; s = root.request.selection;
        s.click(b.indexOfPath(root.base + "/Alpha.txt"), Qt.NoModifier);
        s.click(b.indexOfPath(root.base + "/item2.txt"), Qt.ControlModifier);
        b.navigate(root.base + "/empty");
    });
    root.step(() => root.requestReady() && b.currentPath.endsWith("/empty") && !Places.loading, function() {
        if (typeof Places.addFavorite === "function") {
            root.same("places.favorite-reorder", Places.favorites[0].path, favorite);
            Places.removeFavorite(favorite);
        }
        b.back();
    });
    root.step(() => root.requestReady() && b.currentPath === root.base && !Places.loading, function() {
        root.same("places.history-selection", s.selectedPaths, [root.base + "/Alpha.txt", root.base + "/item2.txt"]);
        root.same("places.history-cursor", b.entry(s.cursor) ? b.entry(s.cursor).name : "", "item2.txt");
        if (typeof Places.addFavorite === "function") root.report("places.favorite-remove", !Places.favorites.some(p => p.path === favorite), Places.favorites);
        root.report("places.drop-owner", typeof root.request.locateDrop === "function", null);
        if (typeof root.request.locateDrop === "function") root.request.locateDrop([Paths.pathToUri(root.aux + "/escaped/hash#name/fixture.txt").uri]);
    });
    root.step(() => typeof root.request.locateDrop !== "function" || (root.requestReady() && b.currentPath.endsWith("hash#name")), function() {
        if (typeof root.request.locateDrop === "function") {
            root.same("places.drop-locates-file", s.selectedPaths, [root.aux + "/escaped/hash#name/fixture.txt"]);
            root.same("places.drop-does-not-accept", root.responses.length, 0);
            var before = b.currentPath;
            root.same("places.drop-rejects-network", root.request.locateDrop(["https://example.invalid/file"]), false);
            root.same("places.drop-rejects-many", root.request.locateDrop(["file:///one", "file:///two"]), false);
            root.same("places.drop-invalid-keeps-path", b.currentPath, before);
        }
        if (typeof root.request.locateDrop === "function") {
            prettyAccepted = root.request.locateDrop([Paths.pathToUri(root.aux + "/escaped/With space/fixture.txt").uri.replace(/%20/g, " ")]);
            root.report("places.drop-pretty-QUrl", prettyAccepted, null);
        }
    });
    root.step(() => !prettyAccepted || (root.requestReady() && b.currentPath.endsWith("With space")), function() {
        if (prettyAccepted) root.same("places.drop-pretty-consumer", s.selectedPaths, [root.aux + "/escaped/With space/fixture.txt"]);
        root.request.cancel();
    });
}
