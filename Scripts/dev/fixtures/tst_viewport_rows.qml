import QtQuick
import QtTest
import "../../../Helpers/ViewportRows.js" as ViewportRows

TestCase {
  name: "ViewportRows"

  Item {
    id: page
    y: 1000
    Item {
      id: section
      y: 30
      Item {
        id: list
        y: 7
        property real offset: ViewportRows.offsetWithin(list, page)
      }
    }
  }

  function test_offsetWithin() {
    compare(list.offset, 37);
    section.y = 50;
    compare(list.offset, 57);
    compare(ViewportRows.offsetWithin(page, page), 0);
  }

  function range(top, bottom, heights = [10, 20, 10]) {
    const rows = ViewportRows.inView(heights, 5, top, bottom);
    return [rows.first, rows.last];
  }

  // Rows at 0-10, 15-35 and 40-50.
  function test_inView() {
    compare(range(0, 100), [0, 2]);
    compare(range(-50, 5), [0, 0]);
    compare(range(10, 15), [0, -1]);
    compare(range(20, 41), [1, 2]);
    compare(range(35, 60), [2, 2]);
    compare(range(50, 60), [0, -1]);
    compare(range(0, 100, []), [0, -1]);
  }

  function test_lineCount() {
    const width = text => text.length;
    compare(ViewportRows.lineCount("", 10, width), 0);
    compare(ViewportRows.lineCount(undefined, 10, width), 0);
    compare(ViewportRows.lineCount("ten letter", 10, width), 1);
    compare(ViewportRows.lineCount("ten letters", 10, width), 2);
    compare(ViewportRows.lineCount("a\nb", 10, width), 2);
  }
}
