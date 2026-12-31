.import "../../../Modules/FileChooser/FilePathLayout.js" as PathLayout

function build(root, sample, style) {
  root.step(() => true, function() {
    function fit(widths, width) {
      return PathLayout.visibleSegments(widths, width, 20, 5, 10);
    }
    root.same("path-layout.empty", fit([], 0), {first: 0, count: 0, overflow: false});
    root.same("path-layout.all-fit", fit([30, 40, 50, 60], 240), {first: 0, count: 4, overflow: false});
    root.same("path-layout.exact-fit", fit([30, 40, 50, 60], 210), {first: 0, count: 4, overflow: false});
    root.same("path-layout.trailing-two", fit([30, 40, 50, 60], 160), {first: 2, count: 2, overflow: true});
    root.same("path-layout.trailing-one", fit([30, 40, 50, 60], 100), {first: 3, count: 1, overflow: true});
    root.same("path-layout.oversized-leaf", fit([30, 40, 500], 100), {first: 2, count: 1, overflow: true});
    root.same("path-layout.single-leaf", fit([500], 100), {first: 0, count: 1, overflow: false});
    root.same("path-layout.minimum-empty", PathLayout.minimumWidth([], 20, 5, 10, 80), 10);
    root.same("path-layout.minimum-single", PathLayout.minimumWidth([500], 20, 5, 10, 80), 95);
    root.same("path-layout.minimum-prefix", PathLayout.minimumWidth([30, 500], 20, 5, 10, 80), 120);
    root.same("path-layout.minimum-short-leaf", PathLayout.minimumWidth([30, 40], 20, 5, 10, 80), 80);
    root.same("path-layout.no-mutation", (function() {
      var widths = [30, 40, 50];
      fit(widths, 80);
      return widths;
    })(), [30, 40, 50]);
  });
  root.step(() => sample.item && sample.item.measuredWidths().length === 3, function() {
    var crumbs = sample.item;
    var labels = [crumbs.geometry()[0].labels[0]].concat(crumbs.geometry().map(pair => pair.labels[1]));
    root.same("breadcrumbs.measured-widths", crumbs.measuredWidths(),
              labels.map(label => Math.ceil(label.natural) + style.margin2S + crumbs.rowHeight + style.marginXS));
    root.same("breadcrumbs.measured-fonts", labels.map(label => label.weight),
              [style.fontWeightMedium, style.fontWeightMedium, style.fontWeightSemiBold]);
    root.same("breadcrumbs.current-font", crumbs.segmentFont(2).weight, style.fontWeightSemiBold);
    root.breadcrumbMinimum = crumbs.minimumWidth;
    crumbs.width = crumbs.minimumWidth;
  });
  root.step(() => sample.item.compact, function() {
    var crumbs = sample.item;
    root.same("breadcrumbs.overflow-fonts", [crumbs.segmentFont(0).weight, crumbs.segmentFont(crumbs.items.length - 1).weight],
              [style.fontWeightMedium, style.fontWeightSemiBold]);
    root.same("breadcrumbs.minimum-independent-of-fit", crumbs.minimumWidth, root.breadcrumbMinimum);
    crumbs.width = 1200;
    root.breadcrumbSegments = root.breadcrumbSegments.concat([{ name: "New leaf", path: "/first/middle/current/leaf" }]);
  });
  root.step(() => sample.item.items.length === 4 && sample.item.measuredWidths().length === 4, function() {
    var crumbs = sample.item;
    root.same("breadcrumbs.navigation-fonts", [crumbs.segmentFont(2).weight, crumbs.segmentFont(3).weight],
              [style.fontWeightMedium, style.fontWeightSemiBold]);
    crumbs.retainSlots();
    root.same("breadcrumbs.slots-grow", crumbs._segmentSlots, 4);
    root.breadcrumbSegments = root.breadcrumbSegments.slice(0, 1);
  });
  root.step(() => sample.item.items.length === 1 && sample.item.measuredWidths().length === 1, function() {
    var crumbs = sample.item;
    crumbs.retainSlots();
    root.same("breadcrumbs.slots-preserve-focus-owners", crumbs._segmentSlots, 4);
    root.same("breadcrumbs.single-current-font", crumbs.segmentFont(0).weight, style.fontWeightSemiBold);
  });
}
