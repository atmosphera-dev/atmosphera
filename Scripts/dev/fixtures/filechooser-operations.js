function stateCases(root, State) {
    function translate(key, values) {
        return key + (values ? ":" + values.places : "");
    }
    root.same("operations.state-valid-name",
        ["", ".", "..", "../escape", "bad\u0000name", 5, "literal#?%.txt"].map(State.validName),
        [false, false, false, false, false, false, true]);
    for (var code of ["exists", "invalid", "permission", "missing", "changed", "mounted", "unavailable"])
        root.same("operations.message-" + code, State.reason("rename", code, "untouched"), code);
    root.same("operations.message-aliases",
        ["read-only", "name-too-long", "no-trash", "in-trash", "unsupported"].map(code => State.reason("rename", code, "untouched")),
        ["readonly", "long", "unavailable", "unavailable", "unavailable"]);
    root.same("operations.message-trash-untouched",
        ["no-trash", "in-trash", "unsupported"].map(code => State.reason("trash", code, "untouched")),
        ["trash", "trash", "trash"]);
    root.same("operations.message-trash-certain",
        ["partial", "unknown"].map(status => State.reason("trash", "no-trash", status)),
        ["unavailable", "unavailable"]);
    root.same("operations.message-mounted-untouched", State.reason("delete", "mounted", "untouched"), "mounted");
    root.same("operations.message-mounted-uncertain",
        ["partial", "unknown", undefined].map(status => State.reason("delete", "mounted", status)),
        ["unavailable", "unavailable", "unavailable"]);
    root.same("operations.message-done", State.message("trash", {status: "done"}, translate), "");
    root.same("operations.message-fallback", State.message("rename", {status: "failed", code: "read-only"}, translate), "operation-readonly");
    root.same("operations.message-create", State.message("create", {status: "failed", code: "missing"}, translate), "create-folder-unavailable");
    root.same("operations.message-create-exists", State.message("create", {status: "failed", code: "exists"}, translate), "create-folder-exists");
    for (var status of ["partial", "unknown"]) {
        root.same("operations.message-look-" + status,
            State.message("trash", {status: "partial", items: [
                {status: "done"},
                {status: status, code: "no-trash", location: {name: "a"}, places: [{text: "/one #?%"}, {text: "/two"}]}
            ]}, translate),
            "a: operation-unavailable operation-look:/one #?%, /two");
        root.same("operations.message-mounted-look-" + status,
            State.message("delete", {status: "partial", items: [
                {status: status, code: "mounted", location: {name: "drive"}, places: [{text: "/check drive"}]}
            ]}, translate), "drive: operation-unavailable operation-look:/check drive");
        root.same("operations.message-fallback-look-" + status,
            State.message("trash", {status: status, code: "mounted", places: [{text: "/check"}]}, translate),
            "operation-unavailable operation-look:/check");
    }
    root.same("operations.message-mounted-no-item-promise",
        State.message("delete", {status: "failed", code: "mounted"}, translate), "operation-unavailable");
    root.same("operations.message-mixed", State.message("trash", {status: "partial", items: [
        {status: "done"},
        {status: "untouched", code: "no-trash", location: {name: "kept"}},
        {status: "unknown", code: "changed", places: [{text: "/check"}]}
    ]}, translate), "kept: operation-trash\noperation-changed operation-look:/check");
    root.same("operations.message-refused-batch", State.message("delete", {status: "failed", code: "mounted", items: [
        {status: "untouched", code: "mounted", location: {name: "drive"}},
        {status: "untouched", code: "", location: {name: "ordinary.txt"}}
    ]}, translate), "drive: operation-mounted\noperation-nothing-deleted");
    root.same("operations.message-own-reasons", State.message("delete", {status: "failed", code: "mounted", items: [
        {status: "untouched", code: "permission", location: {name: "private"}},
        {status: "untouched", code: "", location: {name: "ordinary.txt"}}
    ]}, translate), "private: operation-permission\noperation-nothing-deleted");
    root.same("operations.message-batch-fallback", State.message("delete", {status: "failed", code: "permission", items: [
        {status: "untouched", code: "", location: {name: "one"}},
        {status: "untouched", code: "", location: {name: "two"}}
    ]}, translate), "operation-permission\noperation-nothing-deleted");
    root.same("operations.message-partial-no-batch-promise", State.message("delete", {status: "partial", code: "mounted", items: [
        {status: "done", location: {name: "gone"}},
        {status: "untouched", code: "mounted", location: {name: "drive"}},
        {status: "untouched", code: "", location: {name: "ordinary.txt"}}
    ]}, translate), "drive: operation-mounted");
    root.same("operations.told-without-rows", ["create", "rename", "trash", "delete"].map(kind => State.toldWithoutRows?.(kind)), [false, false, true, true]);
    var entry = {identity: "opaque"};
    root.same("operations.confirmation-entries", State.confirmation({status: "done", items: [{exists: true, entry: entry}]}), [entry]);
    root.same("operations.confirmation-refuses", [
        {status: "done", items: []},
        {status: "done", items: [{exists: false}]},
        {status: "partial", items: [{exists: true, entry: entry}]},
        {status: "done", items: [{exists: true, entry: entry, code: "permission"}]},
        {status: "done", items: [{exists: true}]}
    ].map(State.confirmation), [null, null, null, null, null]);
    root.same("operations.inspection-missing", State.inspectionError({status: "done", items: [
        {exists: true, entry: entry},
        {exists: false, location: {name: "missing"}}
    ]}), {status: "failed", code: "missing", items: [{location: {name: "missing"}, status: "untouched", code: "missing"}]});
}

function build(root, Paths, State) {
    var folder = root.aux + "/operations", ops, events = [], recording = false;
    function applied() { if (recording) events.push({kind: "applied"}); }
    function renamed() { if (recording) events.push({kind: "renamed"}); }
    function listing() {
        if (recording)
            events.push({kind: "listing", paths: root.request.selection.selectedPaths.slice(),
                cursor: root.request.browser.entry(root.request.selection.cursor)?.path || ""});
    }
    function ready() { return root.requestReady() && (!ops || !ops.busy); }
    function choose(name) { root.request.selection.click(root.request.browser.indexOfPath(folder + "/" + name), Qt.NoModifier); }
    root.step(() => true, function() {
        stateCases(root, State);
        root.createRequest("save", {current_folder: Paths.encodeBytePath(folder).bytes, current_name: "keep.txt"}, "unit.operations");
    });
    root.step(() => root.requestReady(), function() {
        ops = root.request.browser.operations;
        root.report("operations.single-owner", !!ops, !!ops);
        root.same("operations.current-row-entries", ops._rows([folder + "/first.txt"]).map(row => row.path), [folder + "/first.txt"]);
        root.same("operations.no-path-entries", ops._rows([folder + "/missing"]), []);
        for (var kind of ["rename", "inspect", "trash"]) {
            ops.renameError = "";
            ops.errorText = "";
            ops._start(kind, [folder + "/missing"], {name: "not-created"});
            root.report("operations.missing-row-" + kind,
                (kind === "rename" ? ops.renameError : ops.errorText) !== "", kind);
        }
        ops.renameError = "";
        ops.errorText = "";
        var browser = root.request.browser, checked = browser.entry(browser.indexOfPath(folder + "/taken.txt")).entry;
        var stale = {path: folder + "/taken.txt", name: "old label", directory: true, size: 999, modified: new Date(0)};
        ops._job = {kind: "inspect", folder: browser.currentPath, generation: ops._generation,
                    paths: [stale.path], items: [stale]};
        ops._finish({status: "done", items: [{exists: true, entry: checked}]});
        root.same("operations.delete-checked-facts", ops.pendingDeleteItems.map(item =>
            [item.path, item.name, item.directory, item.size, Number(item.modified)]),
            [[folder + "/taken.txt", checked.name, checked.isFolder, checked.size, Number(checked.modified)]]);
        // Entries compare by value. As JSON they never end: a path has its parents.
        root.report("operations.delete-checked-identity", ops._pendingDelete.entries[0] === checked, ops.pendingDeleteItems.map(item => item.path));
        ops.declineDelete();
        ops.renameApplied.connect(applied);
        ops.renamed.connect(renamed);
        root.request.browser.listingChanged.connect(listing);
    });
    // Old trees report red without throwing or truncating the preceding suite.
    root.step(ready, function() {
        if (ops) {
            choose("first.txt"); ops.beginRename();
            recording = true;
            ops.rename("renamed #%.txt");
        }
    });
    root.step(() => ready() && (!ops || root.request.browser.indexOfPath(folder + "/renamed #%.txt") >= 0), function() {
        if (!ops) return;
        root.same("operations.rename-model-selection-name", [root.request.selection.selectedPaths, root.request.saveName, ops.renaming], [[folder + "/renamed #%.txt"], "renamed #%.txt", false]);
        root.same("operations.rename-cursor", root.request.browser.entry(root.request.selection.cursor).path, folder + "/renamed #%.txt");
        recording = false;
        var order = events.map(event => event.kind);
        var changes = events.filter(event => event.kind === "listing");
        root.report("operations.rename-event-order",
            order.filter(kind => kind === "applied").length === 1
            && order.filter(kind => kind === "renamed").length === 1
            && order.indexOf("applied") < order.indexOf("renamed")
            && changes.length > 0 && order.indexOf("renamed") < order.indexOf("listing")
            && changes.every(event => event.paths.length === 1 && event.paths[0] === folder + "/renamed #%.txt"
                && event.cursor === folder + "/renamed #%.txt"), events);
        ops.renameApplied.disconnect(applied);
        ops.renamed.disconnect(renamed);
        root.request.browser.listingChanged.disconnect(listing);
        // A no-op may have no native entryRenamed edge. Finished must still
        // close the editor and preserve the consumer's exact selection/name.
        ops.beginRename(); ops.rename("renamed #%.txt");
    });
    root.step(ready, function() {
        if (!ops) return;
        root.same("operations.rename-noop",
            [ops.renaming, ops.renameError, root.request.selection.selectedPaths,
             root.request.browser.entry(root.request.selection.cursor)?.path, root.request.saveName],
            [false, "", [folder + "/renamed #%.txt"], folder + "/renamed #%.txt", "renamed #%.txt"]);
        ops.beginRename(); ops.rename("taken.txt");
    });
    root.step(() => ready() && (!ops || ops.renameError !== ""), function() {
        if (!ops) return;
        root.report("operations.rename-no-overwrite", ops.renaming && ops.renameError !== "", ops.renameError);
        ops.rename("../outside");
        root.report("operations.rename-invalid", ops.renameError !== "", ops.renameError);
        ops.cancelRename();
        choose("renamed #%.txt"); ops.trash();
    });
    root.step(() => ready() && (!ops || root.request.browser.indexOfPath(folder + "/renamed #%.txt") < 0), function() {
        if (!ops) return;
        root.same("operations.trash-reconciles", [root.request.selection.selectedPaths, root.request.selection.cursor], [[], -1]);
        choose("directory"); ops.requestDelete();
    });
    root.step(() => ready() && (!ops || ops.pendingDelete.length > 0), function() {
        if (!ops) return;
        root.report("operations.delete-awaits-confirmation", root.request.browser.indexOfPath(folder + "/directory") >= 0, ops.pendingDelete);
        root.same("operations.delete-question-items", ops.pendingDeleteItems.map(item => ({path: item.path, name: item.name, directory: item.directory})),
                  [{path: folder + "/directory", name: "directory", directory: true}]);
        ops.declineDelete();
        root.same("operations.delete-decline-retains", [ops.pendingDelete, root.request.settled], [[], false]);
        ops.requestDelete();
    });
    root.step(() => ready() && (!ops || ops.pendingDelete.length > 0), function() { if (ops) ops.confirmDelete(); });
    root.step(() => ready() && (!ops || root.request.browser.indexOfPath(folder + "/directory") < 0), function() {
        if (!ops) return;
        root.same("operations.delete-reconciles", [root.request.selection.selectedPaths, ops.pendingDelete], [[], []]);
        root.request.browser.beginCreateFolder(); root.request.browser.createFolder("new folder");
    });
    root.step(() => ready() && (!ops || root.request.browser.indexOfPath(folder + "/new folder") >= 0), function() {
        if (!ops) return;
        root.same("operations.create-shares-owner", [ops.creatingFolder, root.request.selection.cursor], [false, root.request.browser.indexOfPath(folder + "/new folder")]);
        choose("taken.txt"); ops.beginRename(); root.request.browser.navigate(root.base);
    });
    root.step(ready, function() {
        if (ops) root.same("operations.navigation-retires-intents", [ops.renaming, ops.pendingDelete], [false, []]);
        root.request.cancel();
        root.createRequest("open", {current_folder: Paths.encodeBytePath(folder).bytes, current_filter: ["Text", [[0, "*.txt"]]]}, "unit.operations-filter");
        ops = null;
    });
    root.step(() => root.requestReady(), function() {
        ops = root.request.browser.operations;
        if (ops) { choose("taken.txt"); ops.beginRename(); ops.rename("filtered-out.png"); }
    });
    root.step(() => !ops || !ops.busy, function() {
        if (ops) root.report("operations.rename-filtered-out-finishes", !ops.busy && !ops.renaming && root.request.browser.indexOfPath(folder + "/filtered-out.png") < 0, ops.busy);
        root.request.cancel();
    });
}
