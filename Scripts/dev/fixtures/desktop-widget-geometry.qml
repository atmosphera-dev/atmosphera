import QtQuick
import Quickshell
import "../../../Helpers/DesktopWidgetGeometry.js" as Desktop
import "../../../Helpers/SectionWidgetCommands.js" as Sections
import "../../../Helpers/ViewportGeometry.js" as Viewport

ShellRoot {
  function equal(actual, expected, name) {
    if (expected?.width !== undefined)
      expected = {
        x: expected.x,
        y: expected.y,
        width: expected.width,
        height: expected.height
      };
    else if (expected?.x !== undefined)
      expected = {
        x: expected.x,
        y: expected.y
      };
    if (JSON.stringify(actual) !== JSON.stringify(expected))
      throw new Error(`${name}: ${JSON.stringify(actual)} != ${JSON.stringify(expected)}`);
  }

  function testFit() {
    const view = Qt.size(100, 100);
    const native = Qt.rect(7.5, 12.2, 24.5, 23.4);
    equal(Viewport.fitViewportRect(native, view), Qt.rect(8, 12, 24.5, 23.4), "round on the logical pixel grid");
    equal(Viewport.fitViewportRect(Qt.rect(-3, 98, 10, 10.3), view), Qt.rect(0, 89.7, 10, 10.3), "clamp after rounding");
    equal(Viewport.fitViewportRect(Qt.rect(999, -999, 25, 35), view, {
                                     stepX: 20,
                                     stepY: 18
                                   }), Qt.rect(60, 0, 25, 35), "grid fits opposite edges");
    equal(Viewport.fitViewportRect(Qt.rect(55, 55, 200, 50), view, {
                                     preserveAspect: true
                                   }), Qt.rect(0, 55, 100, 25), "uniform presentation-only reduction");
    equal(Viewport.fitViewportRect(Qt.rect(55, 55, 200, 50), view), Qt.rect(0, 50, 100, 50), "cap reflowing panel axes independently");
    equal(Viewport.fitViewportRect(native, Qt.size(0, 100), {
                                     preserveAspect: true
                                   }), Qt.rect(0, 0, 0, 0), "transient empty viewport");
    equal(Viewport.fitViewportRect(Qt.rect(NaN, Infinity, NaN, 10), view), Qt.rect(0, 0, 0, 10), "nonfinite input");
    equal(Viewport.quantizedCoordinate(8, 20, 5, 9), 8, "between grid lines with no admissible cell");
  }

  function testPlacement() {
    const original = Qt.size(1920, 1200);
    const dock = Qt.size(1920, 1080);
    const rect = Qt.rect(920, 1100, 80, 80);
    equal(Desktop.fitLegacyRect(rect, dock, false), Qt.rect(920, 1000, 80, 80), "cold legacy dock is fully visible");
    equal(Desktop.fitLegacyRect(rect, dock, true), Qt.rect(920, 990, 80, 80), "legacy overflow fits whole cells");
    equal(Desktop.fitLegacyRect(rect, original, true), rect, "in-bounds off-grid legacy position is not passively snapped");
    const placement = Desktop.anchorFromRect(rect, original);
    equal(placement, {
            xAnchor: "center",
            yAnchor: "end",
            xOffset: 0,
            yOffset: -20,
            viewportWidth: 1920,
            viewportHeight: 1200
          }, "center and end offsets");
    equal(Desktop.rectFromAnchor(placement, rect, dock), Qt.rect(920, 980, 80, 80), "bottom clearance adapts to the dock");
    equal(Desktop.rectFromAnchor(placement, rect, original), rect, "conversion preserves position and undock restores it");
    const start = Desktop.anchorFromRect(Qt.rect(12, 20, 40, 50), original);
    equal(Desktop.rectFromAnchor(start, Qt.size(40, 50), dock), Qt.rect(12, 20, 40, 50), "start offset");
    const partial = Desktop.fitDragRect(Qt.rect(-90, 1119, 80, 80), dock, true);
    equal(partial, Qt.rect(-60, 1044, 80, 80), "quarter-visible drag snaps inside the permitted interval");
    const dropped = Desktop.anchorFromRect(partial, dock);
    equal(Desktop.fitAnchoredRect(Desktop.rectFromAnchor(dropped, partial, dock), dock, true), partial, "release retains intentional partial placement");
    const fractional = Desktop.fitDragRect(Qt.rect(900, 1200, 80, 81), dock, false);
    equal(fractional, Qt.rect(900, 1059.75, 80, 81), "quarter-visible bound may be fractional");
    equal(Desktop.fitAnchoredRect(Desktop.rectFromAnchor(Desktop.anchorFromRect(fractional, dock), fractional, dock), dock, false), fractional, "fractional quarter-visible drop does not jump");
    equal(Desktop.fitAnchoredRect(Qt.rect(-80, 1059, 80, 80), dock, false), Qt.rect(0, 1059, 80, 80), "recover only fully hidden axis");
    equal(Desktop.centeredPosition(100, 80, 200, 160, Qt.size(80, 108), true), Qt.point(60, 18), "insertion centers with the original grid");
    equal(Desktop.position(7, -20, false, 0, 0, 8, 8), Qt.point(7, 0), "unbounded adapter preserves positioning");
  }

  function testOversizedDrop() {
    const viewport = Qt.size(1000, 1000);
    const natural = Qt.size(2000, 1600);
    const displayed = Desktop.fitDragRect(Qt.rect(0, 40, natural.width, natural.height), viewport, false);
    equal(displayed, Qt.rect(0, 40, 1000, 800), "oversized vertical move");
    const placement = Desktop.anchorFromRect(displayed, viewport, natural);
    equal(placement.xAnchor, "center", "anchor follows the displayed center, not the natural footprint");
    equal(Desktop.fitAnchoredRect(Desktop.rectFromAnchor(placement, natural, viewport), viewport, false), displayed, "oversized drop does not jump");
    equal(Desktop.rectFromAnchor(placement, natural, Qt.size(2400, 2000)), Qt.rect(700, 540, 2000, 1600), "grow preserves the drop's center-relative offsets");
  }

  function testLegacyMigration() {
    const native = Qt.size(1920, 1200);
    const dock = Qt.size(1920, 1080);
    const partial = Qt.rect(920, 1140, 80, 80);
    equal(Desktop.savedLegacyRect(919.6, 1140.2, 80, 80), partial, "migration measures the legacy painted origin");
    const tooFar = Qt.rect(920, 1181, 80, 80);
    const legacy = {
      savedRect: partial
    };
    const valid = Desktop.savedPlacementValid(partial, native);
    equal(valid, true, "native partial placement remains valid");
    equal(Desktop.savedPlacementValid(Qt.rect(-60, -60, 80, 80), native), true, "one quarter visible exactly at both leading edges");
    equal(Desktop.savedPlacementValid(Qt.rect(-61, 1, 80, 80), native), false, "less than one quarter at the left edge");
    equal(Desktop.savedPlacementValid(Qt.rect(1901, 1, 80, 80), native), false, "less than one quarter at the right edge");
    equal(Desktop.savedPlacementValid(tooFar, native), false, "less than one quarter at the bottom edge");
    equal(Desktop.savedPlacementValid(partial, dock), false, "legacy dock placement is invalid");
    equal(Desktop.savedPlacementValid(partial, Qt.size(0, 0)), false, "unconfigured viewport cannot establish provenance");
    equal(Desktop.savedPlacementValid(Qt.rect(1, 1, 2000, 80), native), false, "oversized placement requires presentation scaling");
    equal(Desktop.legacyMountValid("Virtual-1", "Virtual-2", [legacy], native), false, "sole unrelated output cannot migrate native connector rows");
    equal(Desktop.legacyMountValid("Virtual-1", "Virtual-1", [legacy, null], native), false, "incomplete measurements cannot migrate");
    equal(Desktop.legacyDisplayValid("Virtual-1", "Virtual-1", [legacy, null], native), true, "unmeasured widget does not move a valid sibling");
    equal(Desktop.legacyDisplayValid("Virtual-1", "Virtual-1", [legacy, null], dock), false, "measured overflow still fits the legacy layout");
    equal(Desktop.legacyDisplayValid("Virtual-1", "Virtual-2", [legacy, null], native), false, "borrowed connector still fits the legacy layout");
    equal(Desktop.legacyMountValid("Virtual-1", "Virtual-1", [legacy, false], native), true, "bare plugin is outside the placement contract");
    equal(Desktop.legacyMountValid("Virtual-1", "Virtual-1", [legacy], native), true, "native migration is valid");
    equal(Desktop.legacyMountValid("@main", "Virtual-2", [legacy,
                                                          {
                                                            savedRect: tooFar
                                                          }
                                   ], native), false, "logical main requires every widget to fit");
    equal(Desktop.legacyMountValid("@main", "Virtual-2", [legacy], native), true, "logical main can migrate on a compatible mount");
    equal(Desktop.legacyRect(partial, native, true, true), partial, "pre-conversion partial placement draws unchanged, even with grid on");
    const edits = Desktop.legacyPlacementEdits([legacy], native);
    equal(edits.length, 1, "one field edit for the measured legacy widget");
    const placement = edits[0].value;
    equal(Desktop.screenPlacement({
                                    screenPlacement: placement
                                  }), placement, "valid row carries placement provenance");
    equal(Desktop.screenPlacement({
                                    screenPlacement: {
                                      xAnchor: "end",
                                      yAnchor: "start",
                                      xOffset: 7,
                                      yOffset: 5
                                    }
                                  }), null, "missing viewport provenance uses legacy placement");
    equal(Desktop.fitAnchoredRect(Desktop.rectFromAnchor(placement, partial, native), native, true), partial, "converted partial placement draws in the identical position");
    equal(Desktop.legacyPlacementEdits([
                                         {
                                           savedRect: partial,
                                           placement
                                         }
                                       ], native), [], "migration is idempotent");
  }

  function testTransfer() {
    const submitted = [];
    const interaction = Sections.capture({
                                           sections: [
                                             {
                                               id: "native",
                                               length: 1
                                             },
                                             {
                                               id: "dock",
                                               length: 0
                                             }
                                           ],
                                           transferFields: {
                                             x: 100,
                                             y: 100,
                                             scale: 1
                                           },
                                           transferUnsetFields: ["screenPlacement"],
                                           createEditor: () => ({
                                             initialValue: [
                                               {
                                                 id: "AppShortcut",
                                                 screenPlacement: {
                                                   xAnchor: "end"
                                                 }
                                               }
                                             ],
                                             endpoint: (index, target) => ({
                                               index,
                                               target
                                             }),
    target: index => index,
    submit: function (edits, callback) {
      submitted.push(...edits);
      callback({
                 status: "admitted",
                 refreshState: "current"
               });
      return true;
    },
    detach: () => {}
  }),
  onChanged: () => {}
}, "native", 0);
equal(interaction.submit("move", "dock"), true, "layout transfer is accepted");
equal(submitted, [
        {
          op: "transfer",
          from: {
            index: 0,
            target: 0
          },
          to: {
            index: 0,
            target: 1
          }
        },
        {
          op: "set",
          index: 0,
          field: "scale",
          value: 1,
          at: 1
        },
        {
          op: "set",
          index: 0,
          field: "x",
          value: 100,
          at: 1
        },
        {
          op: "set",
          index: 0,
          field: "y",
          value: 100,
          at: 1
        },
        {
          op: "unset",
          index: 0,
          field: "screenPlacement",
          at: 1
        }
      ], "old anchor is cleared in the same transfer as the destination reset");
interaction.detach();
}

function runTests() {
  try {
    testFit();
    testPlacement();
    testOversizedDrop();
    testLegacyMigration();
    testTransfer();
    console.info("desktop-widget-geometry: PASS");
    Qt.exit(0);
  } catch (error) {
    console.error(error);
    Qt.exit(1);
  }
}

Component.onCompleted: Qt.callLater(runTests)
}
