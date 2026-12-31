.import "../../../Modules/FileChooser/FileChooserLayout.js" as Layout

function build(root) {
  function fitSize(preferred, minimum, output, inset) {
    return {width: Layout.fitPanelExtent(preferred.width, minimum.width, output.width, inset),
      height: Layout.fitPanelExtent(preferred.height, minimum.height, output.height, inset)};
  }
  root.step(() => true, function() {
    var size = {width: 560, height: 480}, output = {width: 1280, height: 800};
    root.same("overlay.centered", Layout.keepOnScreen({x: NaN, y: NaN}, size, output), {x: 360, y: 160});
    root.same("overlay.inside", Layout.keepOnScreen({x: 50, y: 40}, size, output), {x: 50, y: 40});
    root.same("overlay.top-left", Layout.keepOnScreen({x: -99, y: -99}, size, output), {x: 0, y: 0});
    root.same("overlay.bottom-right", Layout.keepOnScreen({x: 2000, y: 2000}, size, output), {x: 720, y: 320});
    root.same("overlay.output-shrinks", Layout.keepOnScreen({x: 700, y: 300}, size, {width: 800, height: 600}), {x: 240, y: 120});
    root.same("overlay.dialog-grows", Layout.keepOnScreen({x: 700, y: 300}, {width: 900, height: 700}, output), {x: 380, y: 100});
    root.same("overlay.not-yet-fitted", Layout.keepOnScreen({x: 20, y: 30}, {width: 1600, height: 900}, output), {x: 0, y: 0});
    var preferred = {width: 1600, height: 900}, minimum = {width: 560, height: 480};
    root.same("overlay.saved-size-fits-output", fitSize(preferred, minimum, {width: 800, height: 600}, 36),
      {width: 764, height: 564});
    root.same("overlay.minimum-gives-way-to-output", fitSize(preferred, {width: 900, height: 700},
      {width: 800, height: 600}, 36), {width: 764, height: 564});
    root.same("overlay.small-preference-keeps-minimum", fitSize({width: 1, height: 1}, minimum, output, 36), minimum);
    root.same("overlay.saved-size-not-overwritten", preferred, {width: 1600, height: 900});
    var bounds = {x: -100, y: -300, width: 560, height: 480};
    var position = {x: 0, y: -200}, popup = {width: 280, height: 200};
    root.same("popup.inside", Layout.boundPopup(position, popup, bounds), {x: 0, y: -200, width: 280, height: 200});
    root.same("popup.top-left", Layout.boundPopup({x: -900, y: -900}, popup, bounds), {x: -100, y: -300, width: 280, height: 200});
    root.same("popup.bottom-right", Layout.boundPopup({x: 900, y: 900}, popup, bounds), {x: 180, y: -20, width: 280, height: 200});
    root.same("popup.oversized", Layout.boundPopup(position, {width: 900, height: 900}, bounds),
      {x: -100, y: -300, width: 560, height: 480});
    root.same("popup.before-layout", Layout.boundPopup(position, popup, {x: 0, y: 0, width: 0, height: 0}),
      {x: 0, y: 0, width: 0, height: 0});
    root.same("popup.inputs-unchanged", [position, popup, bounds],
      [{x: 0, y: -200}, {width: 280, height: 200}, {x: -100, y: -300, width: 560, height: 480}]);
    var surface = {x: -100, y: -100, width: 560, height: 480};
    var control = {x: 0, y: 0, width: 120, height: 40};
    root.same("popup.control-below", Layout.boundPopup({x: 0, y: 40}, popup, surface, control, false),
      {x: 0, y: 40, width: 280, height: 200});
    root.same("popup.control-above-falls-below", Layout.boundPopup(position, popup, surface, control, true),
      {x: 0, y: 40, width: 280, height: 200});
    root.same("popup.control-below-falls-above", Layout.boundPopup(position, popup,
      {x: -100, y: -300, width: 560, height: 400}, control, false),
      {x: 0, y: -200, width: 280, height: 200});
    root.same("popup.control-above", Layout.boundPopup(position, popup, bounds, control, true),
      {x: 0, y: -200, width: 280, height: 200});
    root.same("popup.control-shrinks-above", Layout.boundPopup(position, {width: 280, height: 500}, bounds, control, false),
      {x: 0, y: -300, width: 280, height: 300});
    root.same("popup.control-shrinks-below", Layout.boundPopup(position, {width: 280, height: 500}, surface, control, true),
      {x: 0, y: 40, width: 280, height: 340});
    root.same("popup.control-tie-prefers-above", Layout.boundPopup(position, popup,
      {x: 0, y: -100, width: 500, height: 240}, control, true),
      {x: 0, y: -100, width: 280, height: 100});
    root.same("popup.control-tie-prefers-below", Layout.boundPopup(position, popup,
      {x: 0, y: -100, width: 500, height: 240}, control, false),
      {x: 0, y: 40, width: 280, height: 100});
    root.same("narrow.below-measured-minimum", Layout.narrowLayout(559, 190, 370), true);
    root.same("narrow.at-measured-minimum", Layout.narrowLayout(560, 190, 370), false);
    root.same("narrow.above-measured-minimum", Layout.narrowLayout(561, 190, 370), false);
    root.same("narrow.scale-is-measured", Layout.narrowLayout(800, 380, 740), true);
    // Repeated reads at the boundary have no state or previous-layout input.
    root.same("narrow.stable-at-boundary", [Layout.narrowLayout(560, 190, 370), Layout.narrowLayout(560, 190, 370)], [false, false]);
    root.same("narrow.row-minimum", Layout.rowMinimum([40, 0, 110, 30], 4), 188);
    root.same("narrow.empty-row", Layout.rowMinimum([0, 0], 4), 0);
    root.same("narrow.filter-wide", Layout.filterFieldVisible(false, false, "", false), true);
    root.same("narrow.filter-icon", Layout.filterFieldVisible(true, false, "", false), false);
    root.same("narrow.filter-open", Layout.filterFieldVisible(true, true, "", false), true);
    root.same("narrow.filter-text-stays", Layout.filterFieldVisible(true, false, "Sea", false), true);
    root.same("narrow.location-keeps-editor", Layout.filterFieldVisible(true, true, "Sea", true), false);
  });
}
