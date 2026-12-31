.import "../../../Modules/FileChooser/FileChooserLayout.js" as Layout
.import "../../../Services/Files/FilePaths.js" as Paths

// FloatingWindow's implicit size requests a native configure; the old child
// sizes can remain nonzero until the compositor applies that request.
function nativeSizeReady(window) {
  return window.width === window.implicitWidth && window.height === window.implicitHeight;
}

function build(root) {
  root.step(() => true, function() {
    root.same("bar-window.waits-for-width", nativeSizeReady({width: 1000, height: 600, implicitWidth: 800, implicitHeight: 600}), false);
    root.same("bar-window.waits-for-height", nativeSizeReady({width: 800, height: 480, implicitWidth: 800, implicitHeight: 600}), false);
    root.same("bar-window.configured", nativeSizeReady({width: 800, height: 600, implicitWidth: 800, implicitHeight: 600}), true);
    root.same("bar-summary.empty", Layout.selectionSummary([]), {count: 0, bytes: null});
    root.same("bar-summary.two-files", Layout.selectionSummary([{size: 1024}, {size: 3584}]), {count: 2, bytes: 4608});
    root.same("bar-summary.zero-is-known", Layout.selectionSummary([{size: 0}]), {count: 1, bytes: 0});
    for (var size of [undefined, null, -1, NaN, Infinity, "12"]) {
      root.same("bar-summary.unknown-" + String(size), Layout.selectionSummary([{size: 12}, {size: size}]), {count: 2, bytes: null});
    }
    root.same("bar-summary.missing-snapshot", Layout.selectionSummary([{size: 12}, null]), {count: 2, bytes: null});
    root.same("bar-summary.folder", Layout.selectionSummary([{directory: true, size: 4096}]), {count: 0, bytes: null});
    root.same("bar-summary.mixed-no-zero-folder", Layout.selectionSummary([{size: 12}, {directory: true}]), {count: 1, bytes: null});
    root.same("bar-folder.current", Paths.folderDisplayName([], "/home/tester/Coast"), "Coast");
    root.same("bar-folder.root", Paths.folderDisplayName([], "/"), "/");
    root.same("bar-folder.selected", Paths.folderDisplayName(["/home/tester/Coast/Originals"], "/home/tester/Coast"), "Originals");
    root.same("bar-folder.multiple", Paths.folderDisplayName(["/Coast/First", "/Coast/Second"], "/Coast"), '"First" "Second"');
    root.same("bar-folder.leading-quote-roundtrip", Paths.names(Paths.folderDisplayName(['/Coast/"Quoted'], "/Coast"), false).values, ['"Quoted']);
    root.same("bar-option.fits", Layout.boundedOptionWidth(100, 500), 100);
    root.same("bar-option.long", Layout.boundedOptionWidth(800, 500), 500);
    root.same("bar-option.before-layout", Layout.boundedOptionWidth(100, 0), 0);
    root.same("bar-omitted.folder", Layout.omittedItemCount(true, false, 13), 13);
    root.same("bar-omitted.filtering", Layout.omittedItemCount(true, true, 15), 0);
    root.same("bar-omitted.files", Layout.omittedItemCount(false, false, 13), 0);
    root.same("bar-omitted.none", Layout.omittedItemCount(true, false, 0), 0);
    for (var icon of [48, 64, 80, 96, 112, 128, 160]) {
      for (var scale of [1, 1.5, 2]) {
        for (var width of [800, 941.5, 1800]) {
          var g = Layout.tileGeometry(width * scale, icon * scale, 8 * scale, 4 * scale, 18 * scale);
          var detail = {icon: icon, scale: scale, width: width, geometry: g};
          root.report("bar-grid.fills-row", Math.abs(g.columns * g.cellWidth - width * scale) < .0001, detail);
          root.report("bar-grid.wide-artwork", g.artworkWidth >= 1.5 * g.artworkHeight - .0001, detail);
          root.report("bar-grid.one-cell-contract", Math.abs(g.tileWidth + 4 * scale - g.cellWidth) < .0001
                      && Math.abs(g.tileHeight + 4 * scale - g.cellHeight) < .0001
                      && Math.abs(g.artworkWidth + 16 * scale - g.tileWidth) < .0001
                      && g.artworkHeight === icon * scale, detail);
          root.report("bar-grid.no-empty-lane", (g.columns + 1) * g.minimumWidth > width * scale, detail);
        }
      }
    }
    var tiny = Layout.tileGeometry(0, 96, 8, 4, 18);
    root.same("bar-grid.unlaid-out", [tiny.columns, tiny.cellWidth, tiny.tileWidth, tiny.artworkWidth], [1, 0, 0, 0]);
  });
}
