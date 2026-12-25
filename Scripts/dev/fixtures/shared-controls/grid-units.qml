import QtQuick
import QtQuick.Window
import Quickshell
import "Helpers/GridRows.js" as GridRows
import qs.Commons

ShellRoot {
  Window {
    width: 100
    height: 100
    visible: true
    SharedControlSteps {
      // Three columns of 50 by 50 cells, three rows in view, ten rows in all.
      function edges(changes) {
        const result = GridRows.selectionEdges(Object.assign({
                                                               index: 0,
                                                               count: 30,
                                                               leftToRight: true,
                                                               width: 150,
                                                               height: 150,
                                                               cellWidth: 50,
                                                               cellHeight: 50,
                                                               contentY: 100,
                                                               originY: 0,
                                                               leftMargin: 0,
                                                               rightMargin: 0,
                                                               topMargin: 0,
                                                               bottomMargin: 0
                                                             }, changes));
        return (result.first ? "first" : "") + (result.last ? "last" : "");
      }
      function at(indices, changes) {
        return indices.map(index => edges(Object.assign({
                                                          index: index
                                                        }, changes)));
      }
      Component.onCompleted: run([same("every column of a row is in that row", () => at([5, 6, 7, 8, 9, 11, 12, 13, 14, 15]), ["", "first", "first", "first", "", "", "last", "last", "last", ""]), same("partly visible rows count", () => at([8, 9, 15, 17, 18], {
                                                                                                                                                                                                                                                 contentY: 120
                                                                                                                                                                                                                                               }), ["first", "", "last", "last", ""]), same("a row starting at the bottom edge does not", () => at([15], {
                                                                                                                                                                                                                                                                                                                                                     contentY: 100
                                                                                                                                                                                                                                                                                                                                                   }), [""]), same(
                                    "a fractional row edge is still that edge", () => at([8, 9, 17, 18], {
                                                                                           cellHeight: 0.1,
                                                                                           height: 0.3,
                                                                                           contentY: 0.1 * 3
                                                                                         }), ["", "first", "last", ""]), same("an incomplete last row", () => at([27, 28], {
                                                                                                                                                                   count: 28,
                                                                                                                                                                   contentY: 350
                                                                                                                                                                 }), ["last", ""]), same("a selection outside the model has no row", () => at([-1, 30, NaN]), ["", "", ""]), same("margins narrow the row", () => at([3, 4, 5], {
                                                                                                                                                                                                                                                                                                                       contentY: 100,
                                                                                                                                                                                                                                                                                                                       leftMargin: 30,
                                                                                                                                                                                                                                                                                                                       rightMargin: 20
                                                                                                                                                                                                                                                                                                                     }), ["", "first", "first"]), same("a moved origin",
                                                                                                                                                                                                                                                                                                                                                       () => at([6, 0],
                                                                                                                                                                                                                                                                                                                                                                {
                                                                                                                                                                                                                                                                                                                                                                  originY:
                                                                                                                                                                                                                                                                                                                                                                    -100,
                                                                                                                                                                                                                                                                                                                                                                  contentY:
                                                                                                                                                                                                                                                                                                                                                                    -100
                                                                                                                                                                                                                                                                                                                                                                }), ["last",
                                                                                                                                                                                                                                                                                                                                                                     "first"]),
                                  same("unusable sizes give nothing", () => [
                                  {
                                    cellWidth: 0
                                  },
                                  {
                                    cellHeight: NaN
                                  },
                                  {
                                    height: 0
                                  },
                                  {
                                    width: -1
                                  },
                                  {
                                    originY: NaN
                                  }
                                 ].map(change => edges(Object.assign({
                                                                       index: 7
                                                                     }, change))), ["", "", "", "", ""]), same("a grid filled by columns uses the row in its column", () => at([0, 1, 2, 3, 5], {
                                                                                                                                                                                 leftToRight: false,
                                                                                                                                                                                 contentY: 0
                                                                                                                                                                               }), ["first", "", "last", "first", "last"]), same("one visible row is both", () => edges({
                                                                                                                                                                                                                                                                          index: 7,
                                                                                                                                                                                                                                                                          height: 50
                                                                                                                                                                                                                                                                        }), "firstlast"), same("under an enforced range the cell tells where the rows are", () => [[6,
                                                                                                                                                                                                                                                                                                                                                                    100], [9, 150],
                                                                                                                                                                                                                                                                        [12, 200]].map(([index, itemY]) => edges({
                                                                                                                                                                                                                                                                                                                   index: index,
                                                                                                                                                                                                                                                                                                                   originY: -50,
                                                                                                                                                                                                                                                                                                                   itemY: itemY
                                                                                                                                                                                                                                                                                                                 })), ["first", "", "last"]), same(
                                    "there a cell that does not exist is out of view", () => at([6], {
                                                                                                  itemY: null
                                                                                                }), [""])])
    }
  }
}
