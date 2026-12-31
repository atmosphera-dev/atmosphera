.import "../../../Services/Files/FileBrowserState.js" as State

function navigationOrder(types) {
    return ["leaving", "path", "status", "listing", "finished"].every(type => types.includes(type))
        && types.indexOf("leaving") < types.indexOf("path")
        && types.indexOf("path") < types.lastIndexOf("status")
        && types.lastIndexOf("status") < types.indexOf("listing")
        && types.indexOf("listing") < types.indexOf("finished");
}

function historyOrder(types) {
    return ["listing", "restored", "finished"].every(type => types.includes(type))
        && types.indexOf("listing") < types.indexOf("restored")
        && types.indexOf("restored") < types.indexOf("finished");
}

function build(root, browser, selection, Files, Paths, Types, Places) {
    var folder = root.aux + "/listing";
    var events = [], finished = [], watch = false, view;
    var viewSnapshots = [];
    var beforeRevision, navigation, coalesced, unavailableBrowser;
    function settled() {
        return browser.status === "ready" && browser.listingSettled && !browser.refreshing && !browser._navigation;
    }
    function rows() {
        return Array.from({length: browser.count}, (_, index) => browser.entry(index));
    }
    function record(type) {
        if (watch)
            events.push({type: type, path: browser.currentPath, status: browser.status,
                names: rows().map(row => row.name), selected: selection.selectedPaths.slice()});
    }
    function priorityOrder() {
        var source = [];
        for (var i = 0; i < browser.directory.count; ++i) {
            var row = browser.directory.get(i);
            if (!row.isBroken && row.kind !== "other" && row.targetKind !== "other")
                source.push(browser.pathString(row.path));
        }
        return source.filter(path => browser.priorityPaths.includes(path))
            .concat(source.filter(path => !browser.priorityPaths.includes(path)));
    }
    function mutate(code, args) {
        root.mutateFiles(code, args);
    }
    function requestSettled() {
        var b = root.request && root.request.browser;
        return b && b.status === "ready" && b.listingSettled && !b.refreshing && !b._navigation;
    }
    root.step(settled, function() {
        for (let spec of [
            ["navigation", navigationOrder, ["leaving", "path", "status", "listing", "finished"]],
            ["history", historyOrder, ["listing", "restored", "finished"]]
        ]) {
            root.same("listing." + spec[0] + "-order-present", spec[1](spec[2]), true);
            for (let missing of spec[2])
                root.same("listing." + spec[0] + "-order-missing-" + missing,
                    spec[1](spec[2].filter(type => type !== missing)), false);
            root.same("listing." + spec[0] + "-order-reversed", spec[1](spec[2].slice().reverse()), false);
        }
        root.same("listing.navigation-path", [
            State.navigationPath("~", "/home/me"), State.navigationPath("~/one", "/home/me"),
            State.navigationPath("/a#?%", "/home/me"), State.navigationPath("file:///a%FF", "/home/me"),
            State.navigationPath("relative", "/home/me"), State.navigationPath("~other", "/home/me"),
            State.navigationPath("bad\u0000", "/home/me"), State.navigationPath(null, "/home/me"),
            State.navigationPath("", "/home/me")
        ], ["/home/me", "/home/me/one", "/a#?%", "file:///a%FF", null, null, null, null, null]);
        var empty = Qt.createQmlObject('import qs.Services.Files; FileBrowser {}', root);
        root.same("listing.outcome-pending", empty.listingOutcome, "pending");
        root.same("listing.empty-first-path", [empty.navigate(""), empty.currentPath, empty.status,
            empty.count, empty.entry(0), empty.indexOfPath(folder)], [null, "", "error", 0, null, -1]);
        empty.destroy();
        root.same("listing.portal-rules", [
            State.typeFilter(null), State.typeFilter(["", []]),
            State.typeFilter(["Mixed", [[0, "*.txt"], [1, "image/*"], [0, "literal#?%"], [9, "ignored"]]])
        ], [[], [], [{glob: "*.txt"}, {mime: "image/*"}, {glob: "literal#?%"}]]);
        root.same("listing.folder-reasons",
            ["not-a-folder", "missing", "permission", "link-loop", "name-too-long", "invalid", "not-responding", "", undefined].map(State.folderReason),
            ["not-folder", "missing", "permission", "link-loop", "name-too-long", "unavailable", "unavailable", "unavailable", "unavailable"]);
        root.same("listing.health-decisions", [
            State.healthAction("", "", "/a", false), State.healthAction("", "", "/a", true),
            State.healthAction("missing", "/", "/a", false), State.healthAction("missing", "/a", "/a", true),
            State.healthAction("missing", "", "/a", true), State.healthAction("permission", "/", "/a", false)
        ], ["none", "recover", "leave", "report", "report", "report"]);
        var first = State.publish(null, {path: "/a", historyIndex: -1}).publication;
        var remembered = State.rememberState(first, "selection", {paths: ["/a/file"]});
        var second = State.publish(remembered, {path: "/b", historyIndex: -1}).publication;
        var back = State.publish(second, {path: "/a", historyIndex: 0});
        root.same("listing.history-policy", [first.history[0].state, back.restore,
            State.publish(back.publication, {path: "/a", historyIndex: -1}).publication.history.length,
            State.publish(back.publication, {path: "/c", historyIndex: -1}).publication.history.map(row => row.path)],
            [{}, {selection: {paths: ["/a/file"]}}, 2, ["/a", "/c"]]);
        root.same("listing.path-string", [
            browser.pathString(Files.location(folder + "/hash#question?percent%.txt")),
            browser.pathString(Files.location(folder + "/literal\ufffd.txt")),
            browser.pathString(Files.location(Paths.pathToUri(folder).uri + "/invalid%FF.txt"))
        ], [folder + "/hash#question?percent%.txt", folder + "/literal\ufffd.txt", Paths.pathToUri(folder).uri + "/invalid%FF.txt"]);
        root.same("listing.unknown-facts", [Types.formatSize(undefined), Types.formatSize(NaN),
            Types.formatDate(new Date(NaN)), Types.formatDate(undefined), Types.formatSize(0, Qt.locale("en_US"))],
             ["", "", "", "", "0 B"]);
        view = Qt.createQmlObject('import QtQml; QtObject { property var browser; readonly property var snapshot: {'
            + 'if (!browser) return null; var rows = []; for (var i = 0; i < browser.count; ++i) {'
            + 'var row = browser.entry(i); if (row) rows.push(row.path); }'
            + 'return {path: browser.currentPath, status: browser.status, count: browser.count, rows: rows}; } }', root);
        view.browser = browser;
        view.snapshotChanged.connect(function() { if (watch) viewSnapshots.push(view.snapshot); });
        browser.historyLeaving.connect(function() { record("leaving"); });
        browser.currentPathChanged.connect(function() { record("path"); });
        browser.statusChanged.connect(function() { record("status"); });
        browser.listingChanged.connect(function() { record("listing"); });
        browser.historyRestored.connect(function() { record("restored"); });
        browser.navigationFinished.connect(function(nav, ready) {
            finished.push({navigation: nav, ready: ready});
            record("finished");
        });
        browser.filterText = "";
        browser.saveFilterText = "";
        browser.nameFilter = null;
        browser.sortKey = "name";
        browser.sortDescending = false;
        browser.showHidden = false;
        browser.navigate(folder);
    });
    root.step(settled, function() {
        root.same("listing.special-files", rows().map(row => row.name),
            ["a", "alias", "b", "same-a", "file-link", "hash#question?percent%.txt", "invalid\ufffd.txt", "invalid\ufffd.txt", "literal\ufffd.txt", "target.txt"]);
        var twins = rows().filter(row => row.name === "invalid\ufffd.txt");
        root.same("listing.invalid-utf8-identities", twins.map(row => row.path).sort(),
            [folder + "/invalid\ufffd.txt", Paths.pathToUri(folder).uri + "/invalid%FF.txt"].sort());
        root.report("listing.index-roundtrip", rows().every((row, i) => browser.indexOfPath(row.path) === i), rows().map(row => row.path));
        root.same("listing.invalid-indices", [browser.entry(-1), browser.entry(browser.count),
            browser.indexOfPath(folder + "/broken"), browser.indexOfPath("constructor")], [null, null, -1, -1]);

        // Exercise the actual product filters with unknown-facts rows. Restore
        // the source binding in this same call, before deferred consumers run.
        var synthetic = Qt.createQmlObject('import QtQml.Models; ListModel {}', root);
        synthetic.append({name: "pending", kind: "", targetKind: "", isBroken: false});
        synthetic.append({name: "file", kind: "file", targetKind: "file", isBroken: false});
        synthetic.append({name: "pipe", kind: "other", targetKind: "other", isBroken: false});
        synthetic.append({name: "link-to-pipe", kind: "link", targetKind: "other", isBroken: false});
        synthetic.append({name: "broken", kind: "link", targetKind: "", isBroken: true});
        try {
            browser.model.model = synthetic;
            root.same("listing.pending-facts-visible", browser.model.rowCount(), 2);
        } finally {
            browser.model.model = Qt.binding(function() { return browser.directory; });
            synthetic.destroy();
        }
        selection.selectable = "files";
        selection.multiple = false;
        selection.click(browser.indexOfPath(folder + "/target.txt"), Qt.NoModifier);
        events = [];
        finished = [];
        watch = true;
        navigation = browser.navigate(folder + "/a");
    });
    root.step(settled, function() {
        var types = events.map(event => event.type);
        root.report("listing.navigation-event-order", navigationOrder(types), events);
        root.same("listing.old-rows-before-leaving", events.find(event => event.type === "leaving").selected, [folder + "/target.txt"]);
        root.same("listing.old-listing-before-leaving", events.find(event => event.type === "leaving").names,
            ["a", "alias", "b", "same-a", "file-link", "hash#question?percent%.txt", "invalid\ufffd.txt", "invalid\ufffd.txt", "literal\ufffd.txt", "target.txt"]);
        root.same("listing.new-path-has-new-rows", events.find(event => event.type === "path").names, ["child", "needle.txt"]);
        root.report("listing.navigation-token", finished.length === 1 && finished[0].navigation === navigation && finished[0].ready, finished.length);
        root.report("listing.bound-view-during-switch", viewSnapshots.length > 0 && viewSnapshots.every(function(snapshot) {
            return (snapshot.path !== folder + "/a" || (snapshot.count === snapshot.rows.length
                && snapshot.rows.every(function(path) { return Files.location(path).parent.uri === Files.location(snapshot.path).uri; })))
                && (snapshot.status !== "ready" || snapshot.path === folder + "/a");
        }), viewSnapshots);
        events = [];
        browser.back();
    });
    root.step(settled, function() {
        var types = events.map(event => event.type);
        root.report("listing.history-event-order", historyOrder(types), events);
        root.same("listing.history-restores-selection-cursor", [selection.selectedPaths, browser.entry(selection.cursor).path],
            [[folder + "/target.txt"], folder + "/target.txt"]);
        watch = false;
        events = [];
        beforeRevision = browser.listingRevision;
        coalesced = 0;
        var observing = true;
        browser.listingChanged.connect(function() { if (observing) ++coalesced; });
        browser._rowsChanged();
        browser._rowsChanged();
        browser._rowsChanged();
        Qt.callLater(function() {
            root.same("listing.coalesced-change", coalesced, 1);
            observing = false;
        });
    });
    root.step(() => settled() && browser.listingRevision > beforeRevision, function() {
        root.same("listing.settled-barrier", browser.listingSettled, true);
        root.same("listing.outcome-settled", browser.listingOutcome, "settled");
        // A completed stale token cannot finish or republish the next request.
        var stale = browser.navigate(folder + "/a");
        navigation = browser.navigate(folder + "/b");
        var count = finished.length;
        browser._complete(stale, true, null);
        root.same("listing.stale-completion-ignored", finished.length, count);
        finished = [];
    });
    root.step(settled, function() {
        root.same("listing.newest-navigation", [browser.currentPath, finished.length, finished[0].ready],
            [folder + "/b", 1, true]);
        browser.navigate(folder + "/alias/..");
    });
    root.step(settled, function() {
        root.same("listing.alias-physical-path", browser.currentPath, folder + "/a");
        events = [];
        finished = [];
        watch = true;
        navigation = browser.navigate(folder + "/alias/..");
        root.same("listing.alias-reread-start", [browser.status, browser._navigation.refresh, browser._navigation.published], ["ready", true, true]);
        root.same("listing.alias-no-early-finish", finished.length, 0);
    });
    root.step(() => settled() && finished.length === 1, function() {
        root.same("listing.alias-reread-complete", [browser.currentPath, finished[0].navigation === navigation,
            finished[0].ready, events.filter(event => event.type === "path").length,
            events.filter(event => event.type === "status" && event.status === "loading").length],
            [folder + "/a", true, true, 0, 0]);
    });
    // First-time aliases have no model reset. The model's settled outcome, not
    // whether reset happened, must finish each token without changing history.
    for (let alias of ["/a/child/..", "/same-a/child/.."]) {
        root.step(settled, function() {
            finished = [];
            events = [];
            navigation = browser.navigate(folder + alias);
            root.same("listing.first-alias-async-" + alias, finished.length, 0);
        });
        root.step(() => browser.directory.status === 2 && !browser.directory.refreshing && !browser.directory.arranging, function() {
            root.same("listing.first-alias-finishes-" + alias,
                [browser.status, browser._navigation === null, finished.length, browser.currentPath],
                ["ready", true, 1, folder + "/a"]);
            root.report("listing.first-alias-token-" + alias,
                finished.length === 1 && finished[0].navigation === navigation && finished[0].ready, finished.length);
            root.same("listing.first-alias-no-reset-" + alias,
                events.filter(event => ["leaving", "path"].includes(event.type)), []);
            // Keep the red proof bounded: the next real navigation replaces a
            // stuck token, rather than waiting for a test-only elapsed ceiling.
            if (browser._navigation)
                browser.navigate(folder + "/a");
        });
    }
    root.step(settled, function() {
        browser.navigate(folder + "/missing");
    });
    root.step(() => browser.status === "error" && browser.listingSettled, function() {
        root.same("listing.outcome-retained", browser.listingOutcome, "settled");
        root.report("listing.refused-navigation-keeps-rows", rows().map(row => row.name).join() === "child,needle.txt" && browser.currentPath === folder + "/a", rows().map(row => ({name: row.name, path: row.path})));
        root.same("listing.refused-navigation-not-unavailable", browser.folderUnavailable, false);
        beforeRevision = browser.listingRevision;
        mutate("from pathlib import Path; import sys; Path(sys.argv[1]).write_text('live after refused navigation')", [folder + "/a/live.txt"]);
    });
    root.step(() => browser.status === "error" && browser.listingSettled && browser.listingRevision > beforeRevision && !root.mutationRunning, function() {
        root.same("listing.refused-navigation-live-count", [browser.currentPath, browser.count, rows().map(row => row.name)],
            [folder + "/a", 3, ["child", "live.txt", "needle.txt"]]);
        finished = [];
        navigation = browser.refresh();
        root.same("listing.refresh-repairs-request", Files.location(browser.directory.path).uri, Files.location(folder + "/a").uri);
        root.same("listing.refresh-stays-ready", browser.status, "ready");
    });
    root.step(() => settled() && finished.length === 1, function() {
        root.report("listing.refresh-token-after-refreshed", finished[0].navigation === navigation && finished[0].ready, finished.length);
        watch = false;
        browser.navigate(folder);
    });
    root.step(settled, function() {
        browser.priorityPaths = [folder + "/target.txt", folder + "/a"];
    });
    for (let key of ["name", "size", "type", "modified"]) {
        for (let descending of [false, true]) {
            root.step(settled, function() {
                beforeRevision = browser.listingRevision;
                browser.sortKey = key;
                browser.sortDescending = descending;
            });
            root.step(settled, function() {
                root.same("listing.priority-" + key + "-" + descending, rows().map(row => row.path), priorityOrder());
                root.same("listing.stored-count-" + key + "-" + descending,
                    [browser.count, browser.entryCount()], [browser.model.rowCount(), priorityOrder().length]);
            });
        }
    }
    root.step(settled, function() {
        browser.sortKey = "name";
        browser.sortDescending = false;
        mutate("from pathlib import Path; import sys; Path(sys.argv[1]).write_text('added')", [folder + "/added.txt"]);
    });
    root.step(() => settled() && browser.indexOfPath(folder + "/added.txt") >= 0 && !root.mutationRunning, function() {
        root.same("listing.priority-order-live-add", rows().map(row => row.path), priorityOrder());
        mutate("from pathlib import Path; import sys; Path(sys.argv[1]).rename(sys.argv[2])", [folder + "/added.txt", folder + "/renamed.txt"]);
    });
    root.step(() => settled() && browser.indexOfPath(folder + "/renamed.txt") >= 0 && !root.mutationRunning, function() {
        root.same("listing.priority-order-live", rows().map(row => row.path), priorityOrder());
        browser.priorityPaths = [];
    });
    root.step(settled, function() {
        root.same("listing.no-sorter-keeps-fio-order", rows().map(row => row.path), priorityOrder());
        // Refresh even without row changes must produce exactly one completion.
        navigation = browser.refresh();
        finished = [];
    });
    root.step(() => settled() && finished.length === 1, function() {
        root.report("listing.refresh-with-unchanged-rows", finished[0].navigation === navigation && finished[0].ready, finished.length);
        beforeRevision = browser.listingRevision;
        browser.filterText = "target";
        root.same("listing.filter-keeps-ready", browser.status, "ready");
    });
    root.step(() => settled() && browser.listingRevision > beforeRevision, function() {
        root.same("listing.applied-filter-rows", rows().map(row => row.name), ["target.txt"]);
        browser.filterText = "";
        root.createRequest("open", {current_folder: Paths.encodeBytePath(folder + "/a").bytes}, "unit.listing-barrier");
    });
    for (let attempt = 0; attempt < 3; ++attempt) {
        root.step(requestSettled, function() {
            root.request.filterText = "needle";
        });
        root.step(() => requestSettled() && root.request.browser.filterText === "needle", function() {
            root.request._navigateFor(folder + "/b", {file: folder + "/b/target.txt"});
        });
        root.step(requestSettled, function() {
            root.same("listing.applied-query-navigation-" + attempt, [root.request.browser.currentPath, root.request.filterText,
                root.request.selection.selectedPaths, root.request.browser.count],
                [folder + "/b", "", [folder + "/b/target.txt"], 20001]);
            root.request.browser.back();
        });
        root.step(requestSettled, function() {
            root.request.filterText = "needle";
        });
        root.step(() => requestSettled() && root.request.browser.filterText === "needle", function() {
            root.request.browser.forward();
        });
        root.step(requestSettled, function() {
            root.same("listing.applied-query-history-" + attempt, root.request.selection.selectedPaths, [folder + "/b/target.txt"]);
            root.request.browser.back();
        });
    }
    root.step(requestSettled, function() {
        root.request.cancel();
        root.createRequest("open", {current_folder: Paths.encodeBytePath(folder + "/b").bytes, directory: true}, "unit.listing-dot");
    });
    root.step(requestSettled, function() {
        root.request.beginCreateFolder();
        root.request.browser.createFolder(".created");
    });
    root.step(() => requestSettled() && !root.request.browser.operations.busy && !root.request.browser.creatingFolder, function() {
        root.same("listing.dot-create-applied-query", [root.request.browser.showHidden, root.request.selection.selectedPaths],
            [true, [folder + "/b/.created"]]);
        root.request.cancel();
        browser.navigate(root.base);
    });
    root.step(settled, function() { view.destroy(); });
    for (let alias of ["/a/child/..", "/same-a/child/.."]) {
        root.step(() => !Places.loading, function() {
            Places.addFavorite(folder + alias);
        });
        root.step(() => !Places.loading && Places.isFavorite(folder + alias), function() {
            root.createRequest("open", {current_folder: Paths.encodeBytePath(folder + "/a").bytes}, "unit.alias-bookmark");
        });
        root.step(requestSettled, function() {
            var bookmark = Places.favorites.find(entry => entry.path === folder + alias);
            navigation = root.request.browser.navigate(bookmark.path);
        });
        root.step(() => root.request.browser.directory.status === 2 && !root.request.browser.directory.refreshing && !root.request.browser.directory.arranging, function() {
            root.same("listing.bookmark-alias-finished-" + alias,
                [root.request.browser.currentPath, root.request.busy, root.request.browser._navigation],
                [folder + "/a", false, null]);
            root.request.cancel();
            Places.removeFavorite(folder + alias);
        });
        root.step(() => !Places.loading, function() {
            root.createRequest("open", {current_folder: Paths.encodeBytePath(folder + "/a").bytes}, "unit.alias-typed");
        });
        root.step(requestSettled, function() {
            root.request.submitPath(folder + alias, "location");
        });
        root.step(() => requestSettled() && !root.request.busy, function() {
            root.same("listing.typed-alias-finished-" + alias,
                [root.request.browser.currentPath, root.request.browser._navigation, root.request.settled],
                [folder + "/a", null, false]);
            root.request.cancel();
        });
    }
    root.step(() => !Places.loading, function() {
        root.createRequest("open", {current_folder: Paths.encodeBytePath(folder).bytes}, "unit.alias-elsewhere");
    });
    root.step(requestSettled, function() {
        root.request.submitPath(folder + "/alias/..", "location");
    });
    root.step(() => requestSettled() && !root.request.busy, function() {
        root.same("listing.typed-alias-physical-parent", root.request.browser.currentPath, folder + "/a");
        root.request.cancel();
    });
    root.step(settled, function() {
        browser.navigate(root.aux + "/mime-filter");
        browser.nameFilter = ["Images", [[1, "image/*"]]];
    });
    root.step(settled, function() {
        root.same("listing.image-wildcard-excludes-pdf", rows().map(row => row.name), ["picture.png"]);
        browser.nameFilter = ["PDF image alias", [[1, "image/pdf"]]];
    });
    root.step(settled, function() {
        root.same("listing.exact-image-pdf-alias", rows().map(row => row.name), ["document.pdf"]);
        browser.nameFilter = null;
        browser.navigate(root.base);
    });
    root.step(settled, function() {
        unavailableBrowser = Qt.createQmlObject('import qs.Services.Files; FileBrowser {}', root);
        unavailableBrowser.navigate(folder + "/absent/child");
    });
    root.step(() => unavailableBrowser.status === "error", function() {
        root.same("listing.first-error-nearest-recovery", [unavailableBrowser.currentPath, unavailableBrowser.count,
            unavailableBrowser.folderUnavailable, unavailableBrowser.recoveryPath], ["", 0, true, folder]);
        unavailableBrowser.navigate(unavailableBrowser.recoveryPath);
    });
    root.step(() => unavailableBrowser.status === "ready" && unavailableBrowser.listingSettled, function() {
        root.same("listing.nearest-recovery-opens-existing", [unavailableBrowser.currentPath, unavailableBrowser.folderUnavailable],
            [folder, false]);
        unavailableBrowser.destroy();
    });
}
