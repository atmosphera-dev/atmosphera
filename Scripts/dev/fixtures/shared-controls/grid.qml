import QtQuick
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Widgets

ShellRoot {
  Window {
    width: 400
    height: 400
    visible: true
    NGridView {
      id: plain
      width: 170
      height: 170
      reserveScrollbarSpace: false
      cellWidth: 50
      cellHeight: 50
      model: 30
      delegate: Item {
        width: 50
        height: 50
      }
    }
    // Its originY starts one row above the first row.
    NGridView {
      id: ranged
      x: 200
      width: 170
      height: 170
      reserveScrollbarSpace: false
      cellWidth: 50
      cellHeight: 50
      preferredHighlightBegin: 50
      preferredHighlightEnd: 100
      highlightRangeMode: GridView.StrictlyEnforceRange
      model: 30
      delegate: Item {
        width: 50
        height: 50
      }
    }
    SharedControlSteps {
      id: steps
      function shades(grid) {
        return all(grid, item => item.gradient && item.z === 1);
      }
      // [covers the top edge, covers the bottom edge]
      function shown(grid) {
        return shades(grid).map(shade => shade.opacity);
      }
      // What the delegates themselves show for this scroll position.
      function onEdge(grid, index) {
        const top = grid.itemAtIndex(index).y - grid.contentY, bottom = top + grid.cellHeight;
        return [top <= 0 && bottom > 0, top < grid.height && bottom >= grid.height];
      }
      function select(index, contentY, view) {
        const grid = view ?? plain;
        return {
          name: (view ? "with an enforced range, " : "") + "cell " + index + " at " + contentY,
          act: () => {
            grid.contentY = contentY;
            grid.trackedSelectionIndex = index;
          },
          settle: 2,
          until: () => {
            const edge = onEdge(grid, index);
            return grid.selectionOnFirstVisibleRow === edge[0] && grid.selectionOnLastVisibleRow === edge[1] && JSON.stringify(shown(grid)) === JSON.stringify(edge.map(covered => covered ? 0 : 1));
          }
        };
      }
      Component.onCompleted: run([same("both shades exist", () => shades(plain).length, 2), ...[6, 7, 8, 9, 11, 15, 17].map(index => select(index, 100)), ...[8, 9, 14, 15, 17].map(index => select(index, 120)), ...[6, 8, 11].map(index => select(index, 130)), ...[5, 6, 8, 9, 14, 15, 17, 18].map(index => select(index, 100, ranged)), ...[8, 9, 15].map(index => select(
                                                                                                                                                                                                                                                                                                                                                                         index, 120,
                                                                                                                                                                                                                                                                                                                                                                         ranged))])
    }
  }
}
