// Calls only the chooser mutation owner. Python supplies and inspects fixtures;
// it never performs a create/rename/trash/delete on behalf of a test.
function build(root, Paths, I18n) {
    var base = root.operationRoot, ops, folder, partialResult = null, vanishedPreview;
    function ready() { return root.requestReady() && ops && !ops.busy; }
    function choose(name, extend) {
        var path = folder + "/" + name;
        if (name === "@raw") {
            for (var index = 0; index < root.request.browser.count; index++) {
                var row = root.request.browser.entry(index);
                if (row.name === "invalid\ufffd.txt" && row.path.startsWith("file:")) {
                    path = row.path;
                    break;
                }
            }
        }
        root.request.selection.click(root.request.browser.indexOfPath(path), extend ? Qt.ControlModifier : Qt.NoModifier);
    }
    function python(action, name, extra) {
        root.mutateFiles("import runpy,sys; runpy.run_path(sys.argv[1])[sys.argv[2]](*sys.argv[3:])",
            [root.operationFixture, action, base, name].concat(extra || []));
    }
    function diskCheck(name) {
        root.step(ready, function() { python("verify", name, [root.operationData]); });
        root.step(() => !root.mutationRunning, function() {
            root.report("operations.fs-" + name, root.mutationSucceeded, name);
            root.request.cancel();
        });
    }
    var cases = [
        ...["", ".", "..", "../escape", "bad\u0000name"].map((name, index) => ({id: "invalid-" + index, kind: "create", name: name, reason: "create-folder-invalid"})),
        {id: "create", kind: "create", name: "created"},
        {id: "rename-no-clobber", kind: "rename", target: "source", name: "target", reason: "operation-exists"},
        {id: "rename-no-clobber-link", kind: "rename", target: "source", name: "broken", reason: "operation-exists"},
        {id: "rename-literal-name", kind: "rename", target: "source", name: "r\u00e9sum\u00e9 #%?.txt"},
        {id: "rename-directory", kind: "rename", target: "directory", name: "renamed directory"},
        {id: "missing", kind: "rename", target: "source", name: "new", before: "missing", reason: "operation-missing"},
        {id: "too-long", kind: "create", name: "a".repeat(300), reason: "create-folder-long"},
        {id: "permission", kind: "create", name: "denied", before: "deny", reason: "create-folder-permission"},
        {id: "delete-changed-identity", kind: "delete", target: "target", confirmed: "replace", reason: "operation-changed"},
        {id: "delete-tree-no-follow", kind: "delete", target: "directory"},
        {id: "delete-link-not-target", kind: "delete", target: "outside-link"},
        {id: "delete-keeps-mount-inside", kind: "delete", target: "holds a drive", reason: "operation-mounted"},
        {id: "delete-keeps-mount-itself", kind: "delete", target: "direct", reason: "operation-mounted"},
        {id: "delete-mount-touches-nothing", kind: "delete", target: "holds a drive", batch: true, reason: "operation-mounted"},
        {id: "delete-beside-mount", kind: "delete", target: "beside"},
        {id: "trash-literal", kind: "trash", target: "r\u00e9sum\u00e9 #%?.txt"},
        ...["trash-collision", "trash-recoverable-bytes", "trash-freedesktop-metadata"].map(id => ({id: id, kind: "trash", target: "r\u00e9sum\u00e9 #%?.txt", twice: true})),
        {id: "trash-link-not-target", kind: "trash", target: "link-to-keep"},
        {id: "partial-result", kind: "delete", target: "partial", second: "vanishing", confirmed: "hold"},
        {id: "no-delete-without-snapshot", kind: "unconfirmed", target: "target"},
        {id: "invalid-utf8-rename", kind: "rename", target: "@raw", name: "renamed-raw #%?.txt"},
        {id: "invalid-utf8-trash", kind: "trash", target: "@raw"},
        {id: "invalid-utf8-delete", kind: "delete", target: "@raw"},
        {id: "replaced-folder", kind: "delete", target: "partial", confirmed: "hold", replaced: true}
    ];
    for (let spec of cases) {
        root.step(() => true, function() {
            ops = null;
            partialResult = null;
            folder = base + "/" + spec.id;
            if (spec.replaced) folder += "/shown";
            root.createRequest("open", {current_folder: Paths.encodeBytePath(folder).bytes,
                directory: spec.batch === true || !!spec.second || spec.replaced === true, multiple: spec.batch === true || !!spec.second}, "unit.operation-files." + spec.id);
        });
        root.step(() => root.requestReady(), function() {
            ops = root.request.browser.operations;
            if (spec.target) choose(spec.target);
            if (spec.replaced) {
                var b = root.request.browser, s = root.request.selection;
                vanishedPreview = Qt.createQmlObject('import qs.Services.Files; FilePreview {}', root);
                vanishedPreview.item = Qt.binding(function() { b.listingRevision; return b.entry(s.cursor); });
                root.same("operations.fs-replaced-folder-preview-before", vanishedPreview.path, folder + "/partial");
            }
            if (spec.batch)
                choose("beside", true);
            if (spec.second) choose(spec.second, true);
            if (spec.kind === "rename") ops.beginRename();
            if (spec.before) python("mutate", spec.id, [spec.before]);
        });
        root.step(() => ready() && !root.mutationRunning
            && (spec.before !== "missing" || root.request.browser.indexOfPath(folder + "/source") < 0), function() {
            if (spec.before) root.report("operations.fs-" + spec.id + "-prepared", root.mutationSucceeded, spec.before);
            if (spec.kind === "create") ops.createFolder(spec.name);
            else if (spec.kind === "rename") ops.rename(spec.name);
            else if (spec.kind === "trash") ops.trash();
            else if (spec.kind === "delete") ops.requestDelete();
            else ops.confirmDelete();
        });
        if (spec.kind === "delete") {
            root.step(() => ready() && (ops.pendingDelete.length > 0 || ops.errorText !== ""), function() {
                root.report("operations.fs-" + spec.id + "-confirmation", ops.pendingDelete.length > 0, ops.errorText);
                if (spec.second)
                    root.same("operations.fs-partial-result-retained",
                        ops._pendingDelete.entries.map(entry => entry.name), ["partial", "vanishing"]);
                if (spec.confirmed) python("mutate", spec.id, [spec.confirmed]);
            });
            root.step(() => ready() && !root.mutationRunning, function() {
                if (spec.confirmed) root.report("operations.fs-" + spec.id + "-replaced", root.mutationSucceeded, spec.confirmed);
                ops.confirmDelete();
                if (spec.second || spec.replaced)
                    ops._operation.finished.connect(function(result) { partialResult = result; });
            });
            if (spec.second) {
                root.step(() => true, function() { python("mutate", spec.id, ["finish"]); });
                root.step(() => !root.mutationRunning, function() {
                    root.report("operations.fs-partial-result-after-preflight", root.mutationSucceeded, "held unlink, then vanish");
                });
            }
            if (spec.replaced) {
                root.step(() => true, function() { python("mutate", spec.id, ["replace-folder"]); });
                root.step(() => !root.mutationRunning, function() {
                    root.report("operations.fs-replaced-folder-held", root.mutationSucceeded, "held unlink, then replace shown folder");
                    root.request.browser.refresh();
                });
                root.step(() => root.request.browser.status === "error"
                    && !root.request.browser.refreshing && !root.request.browser._navigation, function() {
                    root.same("operations.fs-replaced-folder-still-running", ops._operation !== null, true);
                    python("mutate", spec.id, ["finish"]);
                });
                root.step(() => partialResult !== null && root.request.browser.status === "error"
                    && !root.mutationRunning && !root.request.browser.refreshing && !root.request.browser._navigation, function() {
                    var b = root.request.browser, s = root.request.selection;
                    root.same("operations.fs-replaced-folder-released", ops.busy, false);
                    root.report("operations.fs-replaced-folder-error", b.errorText !== "", b.errorText);
                    root.same("operations.fs-replaced-folder-ui", [b.count, s.selectedPaths, s.cursor,
                        s.anchor, b.entry(s.cursor), ops._renameNotice, ops.pendingDelete], [0, [], -1, -1, null, null, []]);
                    root.report("operations.fs-replaced-folder-state", !b.directory.loadedPath.valid, {
                        status: b.directory.status, loaded: b.directory.loadedPath.valid, settled: b.listingSettled,
                        pending: b._listingPending, result: partialResult.status
                    });
                    root.same("operations.fs-replaced-folder-listing-published", b._listingPending, false);
                    root.same("operations.fs-replaced-folder-snapshot", s.snapshot(), {paths: [], cursor: "", anchor: ""});
                    root.same("operations.fs-replaced-folder-preview-gone",
                        [vanishedPreview.item, vanishedPreview.path, vanishedPreview.status], [null, "", "idle"]);
                    vanishedPreview.destroy();
                    root.same("operations.fs-replaced-folder-outcome", b.listingOutcome, "ended");
                    // The folder's own error can't say what the delete left behind.
                    root.report("operations.fs-replaced-folder-told", partialResult.status !== "done" && ops.errorText !== "", [partialResult.status, ops.errorText]);
                    var notices = 0;
                    function renamed() { ++notices; }
                    ops.renamed.connect(renamed);
                    ops.renamePath = folder + "/source";
                    ops._renameNotice = {job: {paths: [ops.renamePath]}, path: folder + "/gone"};
                    ops._announceRename();
                    ops.renamed.disconnect(renamed);
                    root.same("operations.fs-replaced-folder-no-rename", [ops._renameNotice, ops.renamePath, notices], [null, "", 0]);
                    python("verify", spec.id, [root.operationData]);
                });
                root.step(() => !root.mutationRunning, function() {
                    root.report("operations.fs-" + spec.id, root.mutationSucceeded, spec.id);
                    root.request.cancel();
                });
                continue;
            }
        }
        if (spec.twice) {
            root.step(ready, function() {
                root.same("operations.fs-" + spec.id + "-first-result", ops.errorText, "");
                python("mutate", spec.id, ["second-trash"]);
            });
            root.step(() => ready() && !root.mutationRunning && root.request.browser.indexOfPath(folder + "/" + spec.target) >= 0, function() {
                root.report("operations.fs-" + spec.id + "-second-prepared", root.mutationSucceeded, spec.target);
                choose(spec.target);
                ops.trash();
            });
        }
        root.step(ready, function() {
            var error = spec.kind === "create" ? ops.createFolderError : spec.kind === "rename" ? ops.renameError : ops.errorText;
            if (spec.batch)
                root.report("operations.fs-refused-batch-message",
                    error.startsWith("holds a drive: ") && !error.includes("beside:")
                    && error.endsWith(I18n.tr("widgets.file-picker.operation-nothing-deleted")), error);
            if (spec.second) {
                // Fresh stat entries survive the watched row disappearing.
                // The chooser's shared batch-result path must report failure
                // for that entry without losing the other entry's success.
                root.report("operations.fs-partial-result-items",
                    partialResult && partialResult.status === "partial"
                    && partialResult.items.length === 2
                    && partialResult.items.some(item => item.status === "done" && item.location.name === "partial")
                    && partialResult.items.some(item => item.status !== "done" && item.location.name === "vanishing")
                    && error.includes("vanishing"), error);
            }
            root.report("operations.fs-" + spec.id + "-result",
                spec.second ? error !== "" : spec.reason ? error.includes(I18n.tr("widgets.file-picker." + spec.reason)) : error === "", error);
        });
        diskCheck(spec.id);
    }
}
