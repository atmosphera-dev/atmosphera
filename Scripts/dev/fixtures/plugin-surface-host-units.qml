import QtQuick
import "../../../Services/Plugins/PluginLoadReceipt.js" as Receipt
import "../../../Services/Plugins/PluginSurface.js" as Surface
import "../../../Services/Plugins/PluginSurfaceInventory.js" as Inventory
import "../../../Services/Plugins/PluginViewLayout.js" as ViewLayout
import qs.Services.Plugins

QtObject {
  id: root

  function runFileAdmission(check, host) {
    const request = {
      root: "/stage",
      revisionId: "revision"
    };
    check(host._validFileRequest(request, "Parts/Preview.qml"), "file admission unit: relative QML path accepted");
    for (const path of [undefined, "", "/Preview.qml", "../Preview.qml", "Parts//Preview.qml", "Preview.js"])
      check(!host._validFileRequest(request, path), "file admission unit: invalid entry refused: " + path);
    check(!host._validFileRequest({
                                    root: "stage",
                                    revisionId: "revision"
                                  }, "Preview.qml"), "file admission unit: relative root refused");
    check(!host._validFileRequest({
                                    root: "/stage",
                                    revisionId: null
                                  }, "Preview.qml"), "file admission unit: invalid revision ID refused");
    host.entryPoint = "panel";
    check(!host._validFileRequest(request, "Preview.qml"), "file admission unit: non-desktop host refused");
    host.entryPoint = "desktopWidget";
  }

  function runTheme(check, screen) {
    const source = PluginLoader.createPreviewTheme(root, {
                                                     entryPoint: "barWidget",
                                                     height: 23
                                                   });
    const theme = source.values;
    check(theme.barHeight === 23 && theme.getBarHeightForScreen(screen) === 23 && theme.getCapsuleHeightForScreen(screen) === 23 && theme.getBarFontSizeForScreen(screen) === 12, "island theme unit: defaults read local cross-axis layout");
    source.layout = {
      barHeight: 41,
      capsuleHeight: 30,
      barFontSize: 17
    };
    check(source.values === theme && theme.barHeight === 41 && theme.capsuleHeight === 30 && theme.barFontSize === 17 && theme.getBarHeightForScreen(screen) === 41 && theme.getCapsuleHeightForScreen(screen) === 30 && theme.getBarFontSizeForScreen(screen) === 17, "island theme unit: live layout feeds all compatibility readers");
    check(String(theme.resolveColorKey("primary")) === String(theme.mPrimary) && theme.colorKeyModel.length === 5, "island theme unit: neutral default palette has the shared key contract");
    source.palette = {
      mOnPrimary: Qt.color("white")
    };
    source.styleValues = {
      marginM: undefined,
      radiusM: 0
    };
    check(String(theme.mPrimary) === "#a8c7fa" && String(theme.resolveColorKey("primary")) === "#a8c7fa" && String(theme.resolveOnColorKey("primary")) === "#ffffff" && theme.colorKeyModel.length === 5 && theme.marginM === 9 && theme.radiusM === 0, "island theme unit: missing members fall back without replacing available tokens");
    source.destroy();
  }

  function runLeasePlacement(check, window) {
    const themeSource = PluginLoader.createPreviewTheme(window.contentItem, {
                                                          entryPoint: "panel"
                                                        });
    const lease = PluginLoader.createPreviewLease(window.contentItem, {
                                                    pluginKey: "surface-a",
                                                    entryPoint: "panel",
                                                    relativeFile: "Parts/Body.qml",
                                                    manifest: ({}),
                                                    revision: ({
                                                                 root: "/unused"
                                                               }),
                                                    onResult: null,
                                                    onReleased: null,
                                                    settingsSnapshot: ({}),
                                                    stateSnapshot: ({}),
                                                    translationsSnapshot: ({}),
                                                    themeSource: themeSource,
                                                    hooks: null
                                                  });
    check(lease?.parent === window.contentItem && lease.Window.window === window, "lease factory unit: lease belongs to the live host scene");
    lease.retire();
    themeSource.destroy();
  }

  function runReleaseOrder(host, rendered, check, duringAcknowledgement) {
    const item = rendered(host);
    const events = [];
    function acknowledge() {
      events.push("acknowledged");
      check(rendered(host) === item && item !== null, "release unit: host acknowledgement precedes serving teardown");
      duringAcknowledgement();
      host.release();
    }
    host.releaseAcknowledged.connect(acknowledge);
    host.release();
    host.releaseAcknowledged.disconnect(acknowledge);
    check(events.join(",") === "acknowledged" && !rendered(host), "release unit: teardown follows exactly one acknowledgement");
    events.push("teardown");
    return function folderSafe() {
      events.push("folder-safe");
      check(events.join(",") === "acknowledged,teardown,folder-safe", "release unit: folder-safe callback follows teardown");
    };
  }

  function runNativeSelection(check, oldDirectory, newDirectory, done) {
    function compile(directory) {
      return PluginLoader.compileNativeEntry("surface-a", "Parts/Strip.qml", directory);
    }
    const installed = compile(oldDirectory);
    let retired = compile(oldDirectory);
    check(installed.component?.status === Component.Ready && retired.component?.status === Component.Ready, "native selection unit: compile produces exact selection");
    retired.component.destroy();
    retired = null;
    Qt.callLater(function collectRetiredSelection() {
      gc();
      const replacement = compile(newDirectory);
      check(replacement.component?.status === Component.Ready && installed.component !== replacement.component, "native selection unit: compile succeeds after component retirement and GC");
      check(installed.revisionId === oldDirectory && replacement.revisionId === newDirectory && String(installed.component.url) !== String(replacement.component.url), "native selection unit: held selections retain their own revisions");
      installed.component.destroy();
      replacement.component.destroy();
      done();
    });
  }

  function run(check) {
    const panel = {
      contentPreferredWidth: 240,
      contentPreferredHeight: 0
    };
    check(ViewLayout.panelPreferredDimension(panel, "contentPreferredWidth") === 240 && ViewLayout.panelPreferredDimension(panel, "contentPreferredHeight") === undefined, "panel declaration unit: axes are independent");
    panel.contentPreferredWidth = -1;
    delete panel.contentPreferredHeight;
    check(ViewLayout.panelPreferredDimension(panel, "contentPreferredWidth") === undefined && ViewLayout.panelPreferredDimension(panel, "contentPreferredHeight") === undefined && ViewLayout.panelPreferredDimension(null, "contentPreferredWidth") === undefined, "panel declaration unit: nonpositive and missing declarations fall back");
    check(Surface.validPaths("/a %?#", "Parts/Sun.qml") && !Surface.validPaths("/a", "../Sun.qml") && !Surface.validPaths("/a", "/Sun.qml"), "lexical admission unit");
    check(Surface.entryUrl("/a %?#", "Parts/Sun.qml") === "file:///a%20%25%3F%23/Parts/Sun.qml", "URL encoding unit");
    const errors = Receipt.diagnostics("file:///a%20%25%3F%23/Parts/Sun.qml:3:5: Unknown property\nMissing required property", "/a %?#", "Entry.qml");
    check(errors.length === 2 && errors[0].relativeFile === "Parts/Sun.qml" && errors[0].line === 3 && errors[0].column === 5 && errors[1].relativeFile === "Entry.qml" && errors[1].line === undefined, "diagnostics unit");
    const entries = Receipt.notAttemptedEntries({
                                                  entryPoints: {
                                                    main: "Main.qml",
                                                    panel: "Entry.qml"
                                                  }
                                                });
    const loaded = Receipt.withEntry(entries, Receipt.entry("panel", "Entry.qml", "create", "instantiated"));
    check(entries[1].status === "not-attempted" && loaded[0].status === "not-attempted" && loaded[1].phase === "create", "entry reduction unit");
    let current = false;
    let calls = 0;
    const callback = Surface.guardedCallback(function fire() {
      ++calls;
    }, function isCurrent() {
      return current;
    });
    callback();
    current = true;
    callback();
    callback();
    check(calls === 1, "guarded callback unit");
    const owner = {}, stranger = {};
    const placement = {
      position: {
        x: 4
      }
    };
    const nativeKinds = ["bar", "panel", "desktop", "controlCenter"];
    const nativeEntries = ["barWidget", "panel", "desktopWidget", "controlCenterWidget"];
    const native = nativeKinds.map((kind, index) => ({
      key: "a",
      owner: null,
      row: Inventory.row("native-" + kind, kind, "output", nativeEntries[index], "installed", placement, "instantiated", true)
    }));
    const preview = Inventory.row("preview", "playground", "editor", "barWidget", "draft", placement, "instantiated", true);
    const records = [...native,
                     {
                       key: "a",
                       owner,
                       row: preview
                     },
                     {
                       key: "b",
                       owner,
                       row: preview
                     }
          ];
    placement.position.x = 9;
    const rows = Inventory.rowsFor(records, "a", owner);
    check(rows.length === 5 && rows[4].revisionId === "draft" && rows[4].placement.position.x === 4, "inventory scopes by key and copies placement");
    rows[0].placement.position.x = 7;
    for (const queryOwner of [stranger, null]) {
      const nativeRows = Inventory.rowsFor(records, "a", queryOwner);
      check(nativeRows.map(row => row.hostKind).join(",") === nativeKinds.join(",") && nativeRows[0].placement.position.x === 4, "inventory includes every native renderer and never returns foreign previews or mutable records");
    }
    const done = Receipt.nativeCompletion({
                                            pluginKey: "a",
                                            requestId: "request",
                                            requestedRevisionId: "/draft",
                                            entries: loaded
                                          }, "/installed", "failed", "broken");
    check(!done.ok && done.error === "broken" && done.requestId === "request" && done.servingRevisionId === "/installed" && done.entries === loaded && Receipt.nativeRevision("/draft/") === "/draft" && Receipt.nativeRevision("draft") === null, "native receipt vocabulary");
    check(Receipt.replacementOutcome({
                                       status: "completed"
                                     }) === "loaded" && Receipt.replacementOutcome({
                                                                                     error: {
                                                                                       code: "plugin-load-cancelled"
                                                                                     }
                                                                                   }) === "cancelled" && Receipt.replacementOutcome({
                                                                                                                                      status: "failed"
                                                                                                                                    }) === "failed", "native receipt outcomes");
  }
}
