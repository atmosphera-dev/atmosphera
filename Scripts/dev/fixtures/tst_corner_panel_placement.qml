import QtQuick
import QtTest
import "../../../Modules/MainScreen/CornerPanelPlacement.js" as Corner

TestCase {
  name: "CornerPanelPlacement"

  function test_placement_data() {
    const rows = [];
    for (const vertical of ["top", "bottom"]) {
      for (const horizontal of ["left", "right"]) {
        for (const bar of ["top", "bottom", "left", "right"]) {
          for (const mode of ["embedded", "floating", "no-frame"]) {
            rows.push({
                        tag: vertical + "-" + horizontal + "-" + bar + "-" + mode,
                        vertical,
                        horizontal,
                        bar,
                        mode
                      });
          }
        }
      }
    }
    return rows;
  }

  function test_placement(row) {
    const anchors = {};
    anchors[row.vertical] = true;
    anchors[row.horizontal] = true;
    const placement = Corner.placementForAnchors(anchors, row.mode !== "floating", row.mode !== "no-frame", row.bar);
    verify(placement !== null, "explicit corner must be shell-managed");
    compare(placement.horizontal, row.horizontal);
    compare(placement.vertical, row.vertical);
    compare(placement.embedded, row.mode === "embedded");

    // 1280x800, 8px frame, 48px bar, 12px floating margin and 1px join.
    const insets = {
      top: Qt.rect(20, 60, 1240, 720),
      bottom: Qt.rect(20, 20, 1240, 720),
      left: Qt.rect(60, 20, 1200, 760),
      right: Qt.rect(20, 20, 1200, 760)
    };
    const barEdges = {
      left: 47,
      right: 1233,
      top: 47,
      bottom: 753
    };
    const inset = insets[row.bar];
    const area = Corner.usableBounds(placement, inset, 1280, 800, 7, barEdges);
    if (row.mode !== "embedded") {
      compare(area, inset);
      return;
    }
    const left = row.horizontal === "left" ? (row.bar === "left" ? 47 : 7) : inset.x;
    const right = row.horizontal === "right" ? (row.bar === "right" ? 1233 : 1273) : inset.x + inset.width;
    const top = row.vertical === "top" ? (row.bar === "top" ? 47 : 7) : inset.y;
    const bottom = row.vertical === "bottom" ? (row.bar === "bottom" ? 753 : 793) : inset.y + inset.height;
    compare(area, Qt.rect(left, top, right - left, bottom - top));
  }

  function test_legacyAnchors() {
    for (const anchors of [
           {},
           {
             top: true
           },
           {
             top: true,
             horizontalCenter: true
           },
           {
             top: true,
             bottom: true,
             right: true
           },
           {
             top: true,
             left: true,
             verticalCenter: true
           },
           {
             top: true,
             left: true,
             right: true
           }
         ]) {
      compare(Corner.placementForAnchors(anchors, true, true, "top"), null);
    }
  }

  function test_exhaustedWorkArea() {
    const placement = Corner.placementForAnchors({
                                                   top: true,
                                                   left: true
                                                 }, true, true, "top");
    verify(placement !== null);
    compare(Corner.usableBounds(placement, Qt.rect(20, 30, 0, 0), 25, 35, 7, {
                                  top: 47
                                }), Qt.rect(7, 47, 13, 0));
  }

  function test_deprecatedFlags() {
    compare(Corner.takeDeprecatedFlags("with-flags", {}), []);
    compare(Corner.takeDeprecatedFlags("with-flags", {
                                         allowAttach: false,
                                         respectPanelWorkArea: true
                                       }), ["allowAttach", "respectPanelWorkArea"]);
    compare(Corner.takeDeprecatedFlags("with-flags", {
                                         allowAttach: false
                                       }), []);
    compare(Corner.takeDeprecatedFlags("other-plugin", {
                                         flattenScreenCorners: false
                                       }), ["flattenScreenCorners"]);
  }

  function test_revealGeometry() {
    const settled = Qt.rect(120, 60, 240, 160);
    for (const horizontal of ["left", "right"]) {
      for (const vertical of ["top", "bottom"]) {
        const placement = {
          horizontal,
          vertical
        };
        const startX = horizontal === "left" ? 120 : 360;
        const startY = vertical === "top" ? 60 : 220;
        compare(Corner.revealBounds(settled, placement, 0), Qt.rect(startX, startY, 0, 0));
        const partial = Qt.rect(horizontal === "left" ? 120 : 300, vertical === "top" ? 60 : 180, 60, 40);
        compare(Corner.revealBounds(settled, placement, .25), partial);
        compare(Corner.revealBounds(settled, placement, 1), settled);
        compare(Corner.revealBounds(settled, placement, .25), partial);
        compare(Corner.revealBounds(settled, placement, 0), Qt.rect(startX, startY, 0, 0));
      }
    }
  }

  function test_revealCompletion() {
    compare(Corner.revealCompletion(false, true, false, 1), "");
    compare(Corner.revealCompletion(true, false, true, 0), "");
    compare(Corner.revealCompletion(true, true, false, 0), "");
    compare(Corner.revealCompletion(true, true, false, .25), "");
    compare(Corner.revealCompletion(true, true, false, 1), "opened");
    compare(Corner.revealCompletion(true, true, true, 1), "");
    compare(Corner.revealCompletion(true, true, true, .25), "");
    compare(Corner.revealCompletion(true, true, true, 0), "closed");
  }

  function test_openingChangesPlacement() {
    compare(Corner.revealCompletion(true, true, false, .25, true), "");
    compare(Corner.revealCompletion(false, true, false, .25, true), "opened");
    compare(Corner.revealCompletion(false, true, false, .25, false), "");
    compare(Corner.revealCompletion(false, false, false, 0, true), "");
    compare(Corner.revealCompletion(false, true, true, .25, true), "");
  }
}
