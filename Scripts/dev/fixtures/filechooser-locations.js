function build(root, Portal, Paths, Memory, Places, preview, presentation, completion) {
    var cases = root.locationCases;
    var look, artwork, previousFolder, previousPrefs;
    root.step(() => !Memory.savePending && !Places.loading, function() {
        previousFolder = Memory.folderFor("");
        previousPrefs = JSON.parse(JSON.stringify(Memory.preferences));
        presentation.active = true;
    });
    root.step(() => !!presentation.item, function() {
        look = presentation.item.look;
        artwork = presentation.item.artwork;
    });
    function request(mode, item) {
        root.createRequest(mode, {current_folder: Portal.encodeBytePath(item.folder).bytes,
            current_name: "chosen.txt"}, "unit.locations");
    }
    function outcome() {
        return root.answered() || (!root.request.busy && !!root.request.errorText);
    }
    function choose(path) {
        root.request.selection.click(root.request.browser.indexOfPath(path), Qt.NoModifier);
    }
    function check(item, name, actual, expected) {
        root.same("locations." + item.label + "-" + name, actual, expected);
    }
    function ready() { return root.requestReady() && !root.request.busy; }
    function completionDone() { return !completion.busy; }
    for (let item of cases) {
        root.step(() => true, function() { request("open", item); });
        root.step(ready, function() {
            var row = root.request.browser.entry(root.request.browser.indexOfPath(item.path));
            check(item, "representation", row?.path, item.path);
            check(item, "path-helpers", [Paths.leaf(item.path), Paths.parent(item.path), Paths.join(item.directory, "child #%.txt")],
                ["twin\ufffd.txt", item.folder, item.raw ? item.directory + "/child%20%23%25.txt" : item.directory + "/child #%.txt"]);
            check(item, "decode-eligibility", typeof Paths.canDecode === "function" ? Paths.canDecode(item.path) : null, !item.raw);
            choose(item.path);
            check(item, "selection", root.request.selection.selectedPaths, [item.path]);
            preview.item = row;
            root.request.browser.operations.copyPath(false);
            root.mutateFiles(`
import subprocess, sys, time
end = time.monotonic() + 5
while True:
    result = subprocess.run(['wl-paste', '--no-newline'], capture_output=True, timeout=2)
    if result.stdout.decode() == sys.argv[1]: break
    if time.monotonic() >= end: raise AssertionError(repr(result.stdout))
    time.sleep(.05)
`, [item.path]);
        });
        root.step(() => preview.status !== "loading" && !root.mutationRunning, function() {
            check(item, "copy", root.mutationSucceeded, true);
            check(item, "text-preview", [preview.status, preview.text], ["ready", item.text]);
            // Raw media is deliberately never passed to the libraries.
            check(item, "text-source", look.sourceUrl, item.uri);
            look.opened = true;
        });
        root.step(() => !!look.renderer, function() {
            check(item, "text-frame", look.renderer.previewState, "ready");
            look.opened = false;
            root.request.accept();
        });
        root.step(outcome, function() {
            check(item, "open", root.responses.map(reply => [reply.response, reply.results.uris]), [[0, [item.uri]]]);
            request("save", item);
        });
        root.step(ready, function() {
            choose(item.path);
            check(item, "save-name", root.request.saveName, item.raw ? "chosen.txt" : "twin\ufffd.txt");
            root.request.accept();
        });
        root.step(() => outcome() || !!root.request.pendingReplace, function() {
            check(item, "save-replace", root.request.pendingReplace, item.raw ? "" : item.path);
            if (root.request.pendingReplace) root.request.confirmReplace();
        });
        root.step(outcome, function() {
            check(item, "save", root.responses.map(reply => [reply.response, reply.results.uris]),
                [[0, [item.raw ? Portal.pathToUri(item.folder + "/chosen.txt").uri : item.uri]]]);
            request("open", item);
        });
        // All four unsupported library kinds must stay on the information frame,
        // with no thumbnail warning or source; the literal image is a real decode.
        for (let kind of ["image", "video", "audio", "pdf"]) {
            let suffix = {image: ".png", video: ".mp4", audio: ".wav", pdf: ".pdf"}[kind];
            root.step(ready, function() {
                preview.item = root.request.browser.entry(root.request.browser.indexOfPath(item.path.slice(0, -4) + suffix));
                look.opened = item.raw || kind === "image";
            });
            root.step(() => !look.opened || (item.raw && look.sourceUrl !== item.uri.slice(0, -4) + suffix)
                || (look.renderer && (look.renderer.previewState === "info" || look.renderer.previewState === "ready" || look.renderer.previewState === "error")), function() {
                if (item.raw) {
                    check(item, kind + "-info", [look.renderer?.previewState, look.sourceUrl, look.playbackState.status], ["info", item.uri.slice(0, -4) + suffix, "idle"]);
                    check(item, kind + "-icon", [artwork.thumbnailState.source, artwork.previewUnavailable], ["", false]);
                } else if (kind === "image") {
                    check(item, "literal-image", look.renderer?.previewState, "ready");
                }
                look.opened = false;
            });
        }
        root.step(ready, function() {
            root.request.browser.navigate(item.directory);
        });
        root.step(ready, function() {
            check(item, "folder", root.request.browser.currentPath, item.directory);
            check(item, "breadcrumbs", Paths.breadcrumbs(item.directory, root.base).slice(-1).map(part => [part.path, part.name]),
                [[item.directory, "twin\ufffd"]]);
            check(item, "favorite-offer", typeof Places.canFavorite === "function" ? Places.canFavorite(item.directory) : null, !item.raw);
            Places.addFavorite(item.directory);
            Memory.remember("unit.locations.folder", item.directory, {});
        });
        root.step(() => !Places.loading && !Memory.savePending, function() {
            check(item, "favorite", Places.isFavorite(item.directory), !item.raw);
            check(item, "favorite-error", Places.errorText, "");
            check(item, "memory", Memory.folderFor("unit.locations.folder") === item.directory, !item.raw);
            if (!item.raw) Places.removeFavorite(item.directory);
            root.request.submitPath("inside.txt", "name");
        });
        root.step(outcome, function() {
            check(item, "relative-resolver", root.responses.map(reply => [reply.response, reply.results.uris]), [[0, [item.directoryUri + "/inside.txt"]]]);
            request("save", item);
        });
        root.step(ready, function() { root.request.browser.navigate(item.directory); });
        root.step(ready, function() {
            // Includes the name-existence reader: append a suffix in a raw folder.
            choose(item.directory + "/inside.txt");
            check(item, "text-leaf-in-folder", root.request.saveName, "inside.txt");
            root.request.accept();
        });
        root.step(() => outcome() || !!root.request.pendingReplace, function() {
            check(item, "replace-in-folder", root.request.pendingReplace, item.directory + "/inside.txt");
            if (root.request.pendingReplace) root.request.declineReplace();
            root.request.editSaveName("new");
            root.request.currentFilter = ["Text", [[0, "*.txt"]]];
            root.request.accept();
        });
        root.step(outcome, function() {
            check(item, "save-folder", root.responses.map(reply => [reply.response, reply.results.uris]), [[0, [item.directoryUri + "/new.txt"]]]);
            root.createRequest("open", {current_folder: Portal.encodeBytePath(item.folder).bytes,
                directory: true}, "unit.locations");
        });
        root.step(ready, function() {
            choose(item.directory);
            root.request.accept();
        });
        root.step(outcome, function() {
            check(item, "open-folder", root.responses.map(reply => [reply.response, reply.results.uris]), [[0, [item.directoryUri]]]);
            request("open", item);
        });
        root.step(ready, function() {
            completion.basePath = item.directory;
            completion.text = "inside";
            completion.refresh();
        });
        root.step(completionDone, function() {
            check(item, "completion-folder", completion.suggestions.map(row => row.path), [item.directory + "/inside.txt"]);
            completion.text = item.directoryUri + "/";
            completion.refresh();
        });
        root.step(completionDone, function() {
            check(item, "completion-uri-folder", completion.suggestions.map(row => row.text), [item.directoryUri + "/inside.txt"]);
            completion.basePath = item.folder;
            completion.text = "twin";
            completion.refresh();
        });
        root.step(completionDone, function() {
            var row = completion.suggestions.find(row => row.path === item.path);
            check(item, "completion-twin", row ? [row.name, row.text] : null, ["twin\ufffd.txt", item.raw ? item.uri : "twin\ufffd.txt"]);
            completion.text = item.uri;
            completion.refresh();
        });
        root.step(completionDone, function() {
            var row = completion.suggestions.find(row => row.path === item.path);
            check(item, "completion-uri-stem", row ? row.text : null, item.uri);
            if (row) root.request.submitPath(row.text, "name");
            else root.request.submitPath(item.path, "name");
        });
        root.step(outcome, function() {
            check(item, "completion-open", root.responses.map(reply => [reply.response, reply.results.uris]), [[0, [item.uri]]]);
            request("save", item);
        });
        root.step(ready, function() { root.request.submitPath(item.uri, "name"); });
        root.step(() => outcome() || !!root.request.pendingReplace, function() {
            if (item.raw) {
                check(item, "typed-save-refuses-loss", [root.request.settled, !!root.request.errorText, root.request.saveName], [false, true, "chosen.txt"]);
            } else {
                check(item, "typed-save-confirmation", root.request.pendingReplace, item.path);
            }
            request("open", item);
        });
        root.step(ready, function() {
            choose(item.path.slice(0, -4) + "-rename.txt");
            root.request.browser.operations.beginRename();
            root.request.browser.operations.rename(item.text + "-renamed.txt");
        });
        root.step(ready, function() {
            check(item, "rename", root.request.selection.selectedPaths, [item.folder + "/" + item.text + "-renamed.txt"]);
            choose(item.path.slice(0, -4) + "-trash.txt");
            root.request.browser.operations.trash();
        });
        root.step(ready, function() {
            check(item, "trash", root.request.browser.indexOfPath(item.path.slice(0, -4) + "-trash.txt"), -1);
            choose(item.path.slice(0, -4) + "-delete.txt");
            root.request.browser.operations.requestDelete();
        });
        root.step(() => root.requestReady() && !root.request.browser.operations.busy && !!root.request.browser.operations.pendingDelete.length, function() {
            check(item, "delete-confirmation", root.request.browser.operations.pendingDelete, [item.path.slice(0, -4) + "-delete.txt"]);
            root.request.browser.operations.confirmDelete();
        });
        root.step(ready, function() {
            check(item, "delete", root.request.browser.indexOfPath(item.path.slice(0, -4) + "-delete.txt"), -1);
            root.request.browser.navigate(item.directory);
        });
        root.step(ready, function() { root.request.browser.operations.createFolder("new #%.folder"); });
        root.step(ready, function() {
            check(item, "create-folder", root.request.browser.indexOfPath(item.raw ? item.directory + "/new%20%23%25.folder" : item.directory + "/new #%.folder") >= 0, true);
            root.request.cancel();
            preview.item = null;
        });
    }
    root.step(() => !Places.loading && !Memory.savePending, function() {
        completion.active = false;
        completion.basePath = root.base;
        completion.text = "";
        presentation.active = false;
        Memory.remember("", previousFolder, previousPrefs);
        root.same("locations.complete", cases.length, 4);
    });
    root.step(() => !Memory.savePending && !Places.loading, function() {});
}
