import QtQuick
import QtTest
import "../../../Helpers/DockLayout.js" as Layout

TestCase {
  id: root
  name: "DockLayout"

  // Positions are sums of up to 60 doubles of a few thousand pixels, good to
  // about 1e-10. A millionth of a pixel is far above that and never visible.
  readonly property real epsilon: 1e-6
  readonly property int iconSize: 48

  function isIcon(kind) {
    return !["divider", "separator", "closed"].includes(kind);
  }

  function icons(count) {
    return Array(count).fill("app");
  }

  function rows() {
    return [
          {
            tag: "single icon",
            kinds: ["app"]
          },
          {
            tag: "single divider",
            kinds: ["divider"]
          },
          {
            tag: "two icons",
            kinds: ["launcher", "app"]
          },
          {
            tag: "divider in a short row",
            kinds: ["launcher", "divider", "app"]
          },
          {
            tag: "mixed row",
            kinds: ["launcher"].concat(icons(5), "divider", icons(4))
          },
          {
            tag: "separators, and a closed divider after one",
            kinds: ["launcher", "app", "separator", "separator", "app", "separator", "closed", "app", "app"]
          },
          {
            tag: "sixty entries",
            kinds: icons(40).concat("divider", icons(19))
          }
        ];
  }

  // Every cell's start, middle and near-end, a sweep that lands anywhere, and
  // the padding on both sides.
  function cursorsFor(rest) {
    const cursors = [-1000, -7, 0, rest.length, rest.length + 7, rest.length + 1000];
    for (const cell of rest.cells)
      cursors.push(cell.start, cell.start + cell.length / 2, cell.start + cell.length - 0.01);
    for (let i = 1; i < 40; i++)
      cursors.push(rest.length * i / 40);
    return cursors;
  }

  // Calls check(shown, cursor, gain) for every cursor, peak and amount.
  function forEachMagnified(rest, check) {
    for (const peak of [1, 1.2, 1.6, 2.5]) {
      for (const amount of [0, 0.01, 0.5, 1]) {
        for (const cursor of cursorsFor(rest))
          check(Layout.magnify(rest, cursor, peak, amount, iconSize), cursor, (peak - 1) * amount);
      }
    }
  }

  function near(actual, expected, message) {
    if (!(Math.abs(actual - expected) <= epsilon))
      fail(message + ": " + actual + " instead of " + expected);
  }

  function clamped(rest, cursor) {
    return Math.max(0, Math.min(rest.length, cursor));
  }

  // Only a closed entry has no length.
  function checkTouching(layout, message, kinds) {
    let end = layout.start;
    layout.cells.forEach((cell, index) => {
      near(cell.start, end, message + ", cell start");
      verify(kinds[index] === "closed" ? cell.length === 0 : cell.length > 0, message + ", cell length");
      end = cell.start + cell.length;
    });
    near(layout.start + layout.length, end, message + ", row end");
  }

  function iconSizes(rest, shown) {
    return rest.cells.map((cell, index) => Layout.shownIconSize(rest, shown, index, iconSize));
  }

  function test_rest_layout() {
    const rest = Layout.restLayout(["launcher", "divider", "app"], 50);
    compare(rest.cells.length, 3);
    [60, 20, 60].forEach((length, index) => near(rest.cells[index].length, length, "cell " + index));
    compare(rest.start, 0);
    near(rest.length, 140, "row length");
    checkTouching(rest, "rest", ["launcher", "divider", "app"]);
  }

  function test_cells_stay_ordered_and_touching_data() {
    return rows();
  }

  function test_cells_stay_ordered_and_touching(data) {
    const rest = Layout.restLayout(data.kinds, iconSize);
    forEachMagnified(rest, (shown, cursor, gain) => {
      compare(shown.cells.length, rest.cells.length);
      checkTouching(shown, "cursor " + cursor + " gain " + gain, data.kinds);
    });
  }

  function test_cursor_is_a_fixed_point_data() {
    return rows();
  }

  // The same entry, and the same spot within it, is under the cursor before and
  // after magnifying.
  function test_cursor_is_a_fixed_point(data) {
    const rest = Layout.restLayout(data.kinds, iconSize);
    forEachMagnified(rest, (shown, cursor, gain) => {
      const message = "cursor " + cursor + " gain " + gain;
      const pointer = clamped(rest, cursor), index = Layout.cellAt(rest, cursor);
      const cell = shown.cells[index];
      verify(cell.start <= pointer + epsilon && pointer <= cell.start + cell.length + epsilon, message + ", cell under the cursor");
      const edges = rest.cells.map(rested => rested.start).concat(rest.length);
      const shownEdges = shown.cells.map(moved => moved.start).concat(shown.start + shown.length);
      edges.forEach((edge, i) => {
        // Edges only move away from the cursor, and one under it doesn't move.
        const before = edge - pointer, after = shownEdges[i] - pointer;
        verify(Math.abs(after) >= Math.abs(before) - epsilon, message + ", edge " + i + " moved closer");
        verify(before * after >= -epsilon, message + ", edge " + i + " crossed the cursor");
      });
    });
  }

  function test_length_is_bounded_data() {
    return rows();
  }

  // Neither side ever needs more than half of the extra room, so a centered row
  // that reserves it stays inside.
  function test_length_is_bounded(data) {
    const rest = Layout.restLayout(data.kinds, iconSize);
    forEachMagnified(rest, (shown, cursor, gain) => {
      const extra = gain * 3 * 1.2 * iconSize, message = "cursor " + cursor + " gain " + gain;
      verify(shown.length >= rest.length - epsilon, message + ", shrank");
      verify(shown.length <= rest.length + extra + epsilon, message + ", length");
      verify(shown.start >= -extra / 2 - epsilon, message + ", start");
      verify(shown.start + shown.length <= rest.length + extra / 2 + epsilon, message + ", end");
    });
  }

  function test_no_magnification_is_the_rest_layout_data() {
    return rows();
  }

  // Exact, because any other number would start a position animation.
  function test_no_magnification_is_the_rest_layout(data) {
    const rest = Layout.restLayout(data.kinds, iconSize);
    for (const cursor of cursorsFor(rest)) {
      for (const shown of [Layout.magnify(rest, cursor, 1.6, 0, iconSize), Layout.magnify(rest, cursor, 1, 1, iconSize)]) {
        verify(shown.start === rest.start && shown.length === rest.length, "row at cursor " + cursor);
        // compare() lets rounding differences through.
        verify(shown.cells.every((cell, i) => cell.start === rest.cells[i].start && cell.length === rest.cells[i].length), "cells at cursor " + cursor);
      }
    }
  }

  function test_icons_grow_towards_the_pointer_data() {
    return [
          {
            tag: "small peak",
            peak: 1.2
          },
          {
            tag: "default peak",
            peak: 1.6
          },
          {
            tag: "largest peak",
            peak: 2.5
          }
        ];
  }

  function test_icons_grow_towards_the_pointer(data) {
    const rest = Layout.restLayout(icons(15), iconSize), middle = 7;
    const cursor = rest.cells[middle].start + rest.cells[middle].length / 2;
    const sizes = iconSizes(rest, Layout.magnify(rest, cursor, data.peak, 1, iconSize));
    // The peak is reached at the pointer itself; a whole icon averages a bit less.
    const growth = sizes[middle] - iconSize, most = (data.peak - 1) * iconSize;
    verify(growth <= most + epsilon && growth >= most * 0.95, "hovered icon grows by " + growth);
    for (let away = 1; away <= 7; away++) {
      near(sizes[middle - away], sizes[middle + away], "both sides at " + away);
      if (away <= 3)
        verify(sizes[middle + away] < sizes[middle + away - 1] - epsilon, "falls off at " + away);
      else
        near(sizes[middle + away], iconSize, "at rest at " + away);
    }
  }

  function test_hovered_icon_is_the_largest_data() {
    return rows();
  }

  function test_hovered_icon_is_the_largest(data) {
    const rest = Layout.restLayout(data.kinds, iconSize);
    forEachMagnified(rest, (shown, cursor, gain) => {
      const index = Layout.cellAt(rest, cursor), sizes = iconSizes(rest, shown);
      if (!isIcon(data.kinds[index]))
        return;
      data.kinds.forEach((kind, i) => {
        if (isIcon(kind))
          verify(sizes[i] <= sizes[index] + epsilon, "cursor " + cursor + " gain " + gain + ", icon " + i);
      });
    });
  }

  function test_cell_at() {
    const rest = Layout.restLayout(["launcher", "divider", "app"], 50);
    for (const [cursor, index] of [[-500, 0], [0, 0], [59, 0], [61, 1], [79, 1], [81, 2], [139, 2], [140, 2], [500, 2]])
      compare(Layout.cellAt(rest, cursor), index, "cursor " + cursor);
    rest.cells.forEach((cell, index) => compare(Layout.cellAt(rest, cell.start), index));
  }

  function test_sweep_visits_each_cell_once_in_order() {
    const rest = Layout.restLayout(icons(6).concat("divider", icons(6)), iconSize), visited = [];
    for (let cursor = -20; cursor < rest.length + 20; cursor += 0.5) {
      const index = Layout.cellAt(rest, cursor);
      if (visited[visited.length - 1] !== index)
        visited.push(index);
    }
    compare(visited, rest.cells.map((cell, index) => index));
  }

  function test_empty_dock() {
    const rest = Layout.restLayout([], iconSize);
    compare(rest.cells, []);
    compare(rest.length, 0);
    for (const cursor of [-5, 0, 5]) {
      const shown = Layout.magnify(rest, cursor, 1.6, 1, iconSize);
      compare(shown.cells, []);
      compare(shown.start, 0);
      compare(shown.length, 0);
      compare(Layout.cellAt(rest, cursor), -1);
      compare(Layout.hoverBand(rest, shown, cursor, iconSize), null);
    }
    compare(Layout.fitIconSize(48, [], 1000, 1, 8), 48);
    compare(Layout.fitIconSize(48, [], 1000, 1.6, 8), 48);
  }

  function test_fit_keeps_the_wanted_size() {
    compare(Layout.fitIconSize(48, icons(5), 2000, 1.6, 8), 48);
    compare(Layout.fitIconSize(48.9, icons(5), 2000, 1.6, 8), 48);
  }

  function test_fit_exact_boundary() {
    // Ten icon cells of 1.2 at 40, and 8 at each end.
    compare(Layout.fitIconSize(64, icons(10), 480 + 16, 1, 8), 40);
    compare(Layout.fitIconSize(64, icons(10), 480 + 15, 1, 8), 39);
    // Peak 2 adds the reach of 3.6 icons.
    compare(Layout.fitIconSize(64, icons(10), 624 + 16, 2, 8), 40);
    compare(Layout.fitIconSize(64, icons(10), 624 + 15, 2, 8), 39);
    // An exact fit is kept whichever way its division rounds.
    for (let count = 1; count <= 60; count++) {
      for (let size = 17; size < 64; size++)
        compare(Layout.fitIconSize(64, icons(count), Layout.restLayout(icons(count), size).length, 1, 0), size, count + " icons");
    }
  }

  function test_fit_has_no_smallest_size_but_one() {
    compare(Layout.fitIconSize(10, icons(3), 2000, 1.6, 8), 10);
    // 48 cells and the reach on 80% of a 540 pixel high screen
    compare(Layout.fitIconSize(48, icons(40), 432, 1.6, 8), 8);
    for (const available of [17, 16, 0, -20])
      compare(Layout.fitIconSize(48, icons(3), available, 1.6, 8), 1, "available " + available);
  }

  function test_fit_is_the_largest_that_fits_data() {
    const cases = [];
    for (const count of [12, 25, 45]) {
      for (const peak of [1, 1.6, 2.5])
        cases.push({
                     tag: count + " icons, peak " + peak,
                     kinds: icons(count).concat("divider", icons(3)),
                     peak: peak
                   });
    }
    return cases;
  }

  // Judged by the rows magnify really produces, at every cursor.
  function test_fit_is_the_largest_that_fits(data) {
    const padding = 8;
    const longest = size => {
      const rest = Layout.restLayout(data.kinds, size);
      return Math.max(...cursorsFor(rest).map(cursor => Layout.magnify(rest, cursor, data.peak, 1, size).length)) + 2 * padding;
    };
    let shrunk = 0;
    for (const available of [288, 432, 864, 1080, 1440, 1920, 2560]) {
      const size = Layout.fitIconSize(96, data.kinds, available, data.peak, padding);
      compare(size, Math.floor(size));
      if (size === 96)
        continue;
      shrunk++;
      verify(longest(size) <= available + 0.001, size + " fits " + available);
      verify(longest(size + 1) > available, size + 1 + " would fit " + available);
    }
    verify(shrunk > 0, "no width made the row shrink");
  }

  function test_drop_index() {
    // Centers at 30, 90, 130, 170 and 230.
    const rest = Layout.restLayout(["launcher", "app", "divider", "app", "app"], 50);
    for (const [cursor, index] of [[-100, 0], [59, 0], [61, 1], [109, 1], [111, 2], [149, 2], [151, 3], [199, 3], [201, 4], [900, 4]])
      compare(Layout.dropIndex(rest, cursor, 0, 4), index, "cursor " + cursor);
  }

  function test_grabbed() {
    const rest = Layout.restLayout(["app", "separator", "app"], 50);
    for (const [index, cursor, length, grab] of [[0, 5, 50, 0], [0, 30, 50, 0.5], [0, 55, 50, 1], [1, 60, 20, 0], [1, 75, 20, 0.75], [2, 110, 50, 0.5]]) {
      near(Layout.grabbed(rest, index, cursor, length), grab, index + " at " + cursor);
      // Held where it was taken it is in its own place
      near(Layout.heldMiddle(cursor, grab, length), rest.cells[index].start + rest.cells[index].length / 2, index + " held at " + cursor);
    }
  }

  // An icon taken at its very end hasn't left its place for the separator beside it.
  function test_held_middle() {
    near(Layout.heldMiddle(100, 0.5, 50), 100, "taken in the middle");
    near(Layout.heldMiddle(100, 0, 50), 125, "taken at its start");
    near(Layout.heldMiddle(100, 1, 50), 75, "taken at its end");
    const rest = Layout.restLayout(["app", "separator", "closed", "app"], 50), drop = (pointer, grab) => Layout.dropIndex(rest, Layout.heldMiddle(pointer, grab, 50), 0, 3);
    compare([drop(5, 0), drop(55, 1)], [0, 0]);
    compare([drop(85, 0), drop(135, 1)], [3, 3]);
    // To the end of the kept ones, right after the separator, and before it
    compare([drop(96, 0.5), drop(80, 0.5), drop(72, 0.5)], [3, 2, 1]);
  }

  function test_drop_index_stays_in_its_range() {
    const rest = Layout.restLayout(["launcher", "app", "app", "divider", "app"], 50);
    for (const [cursor, index] of [[-100, 1], [30, 1], [90, 1], [150, 2], [190, 2], [900, 2]])
      compare(Layout.dropIndex(rest, cursor, 1, 2), index, "cursor " + cursor);
    compare(Layout.dropIndex(rest, 0, 4, 4), 4);
  }

  function test_hover_band_data() {
    return rows();
  }

  function test_hover_band(data) {
    const rest = Layout.restLayout(data.kinds, iconSize), last = rest.cells.length - 1;
    const neighbour = (index, step) => {
      const next = Math.max(0, Math.min(last, index + step));
      return data.kinds[next] === "closed" ? next + step : next;
    };
    forEachMagnified(rest, (shown, cursor, gain) => {
      const message = "cursor " + cursor + " gain " + gain;
      const band = Layout.hoverBand(rest, shown, cursor, iconSize), index = Layout.cellAt(rest, cursor);
      const from = shown.cells[neighbour(index, -1)], to = shown.cells[neighbour(index, 1)];
      near(band.start, from.start, message + ", start");
      near(band.start + band.length, to.start + to.length, message + ", end");
      near(band.height, iconSizes(rest, shown)[index], message + ", height");
      verify(band.height >= iconSize - epsilon, message + ", lower than an icon");
      const pointer = clamped(rest, cursor);
      verify(band.start <= pointer + epsilon && pointer <= band.start + band.length + epsilon, message + ", cursor outside");
    });
  }

  function test_hover_band_at_rest() {
    const rest = Layout.restLayout(icons(5), 50);
    for (const [cursor, start, length] of [[150, 60, 180], [10, 0, 120], [290, 180, 120]]) {
      const band = Layout.hoverBand(rest, rest, cursor, 50);
      near(band.start, start, "start");
      near(band.length, length, "length");
      near(band.height, 50, "height");
    }
  }

  function test_background_leaves_room_on_both_sides_of_the_icons() {
    for (const size of [16, 23, 36, 47, 60]) {
      const inner = Layout.edgePadding(size), outer = Layout.thickness(size) - size - inner;
      verify(inner > 0 && outer >= inner && outer - inner <= 1, "size " + size);
    }
  }

  function test_closed_entries_take_no_room() {
    const rest = Layout.restLayout(["app", "closed", "divider", "closed"], 50);
    compare(rest.cells.map(cell => [cell.start, cell.length]), [[0, 60], [60, 0], [60, 20], [80, 0]]);
    compare(rest.length, 80);
    const shown = Layout.magnify(rest, 30, 1.6, 1, 50);
    compare([shown.cells[1].length, shown.cells[3].length], [0, 0]);
    near(shown.cells[2].start, shown.cells[0].start + shown.cells[0].length, "the next cell");
  }

  function test_mark_stays_on_the_background() {
    for (let size = 1; size <= 60; size++) {
      for (const depth of [0, 2, 4, 14, 30]) {
        const message = "size " + size + " depth " + depth, thickness = Layout.thickness(size);
        const fit = Layout.markFit(size, depth, 2);
        verify(fit.distance >= 0 && fit.distance + depth * fit.scale <= thickness + epsilon, message + ", outside");
        // Only one that doesn't fit gets smaller, and then it fills the background
        compare(fit.scale === 1, depth <= thickness, message + ", scale");
        if (fit.scale < 1)
          near(depth * fit.scale, thickness, message + ", smaller than it has to be");
      }
    }
    // A dot of 4 centered in the 9 below an icon of 36; a number of 14 over the icon
    compare(Layout.markFit(36, 4, 2).distance, 3);
    compare(Layout.markFit(36, 14, 2).distance, 2);
  }

  // Whatever the peak, a dragged icon fits whole beyond the background, and a
  // magnified one can bounce.
  function test_icon_reach() {
    for (const size of [1, 4, 8, 16, 23, 36, 47, 60]) {
      for (const peak of [1, 1.6, 2.5]) {
        const reach = Layout.iconReach(size, peak), message = "size " + size + " peak " + peak;
        const held = Layout.heldStart(1e4, 0.5, size, reach);
        verify(held - size * 0.05 >= Layout.thickness(size) - epsilon, message + ", covered by the dock");
        verify(held + size * 1.05 <= reach + epsilon, message + ", cut off");
        const room = reach - Layout.edgePadding(size) - size * peak;
        near(Layout.bounceHeight(size, room), size / 2, message + ", bounce");
      }
    }
    compare(Layout.bounceHeight(36, 9), 9);
    compare(Layout.bounceHeight(36, -3), 0);
  }

  function test_fits_outside() {
    for (const [room, fits] of [[-9, false], [0, false], [54.9, false], [55.1, true], [300, true]])
      compare(Layout.fitsOutside(50, room), fits, "room " + room);
    // A surface made for the dock always has that room.
    for (const size of [1, 4, 8, 16, 23, 36, 47, 60])
      verify(Layout.fitsOutside(size, Layout.iconReach(size, 1) - Layout.thickness(size)), "size " + size);
  }

  function test_held_icon_stays_under_the_pointer_and_inside() {
    // Taken at a quarter of its length; a margin of 2 leaves room for its scale.
    for (const [pointer, start] of [[100, 90], [12, 2], [11, 2], [-500, 2], [168, 158], [169, 158], [900, 158]])
      near(Layout.heldStart(pointer, 0.25, 40, 200), start, "pointer " + pointer);
  }

  function test_edge_distance() {
    for (const [position, distance] of [["bottom", 170], ["top", 30], ["left", 20], ["right", 280]])
      compare(Layout.edgeDistance(position, 300, 200, 20, 30), distance, position);
  }

  function test_is_away() {
    // A dock from 100 to 300, 54 deep, icons of 36
    for (const [along, distance, away] of [[200, 20, false], [200, 90, false], [200, 90.5, true], [200, -900, false], [64, 20, false], [63, 20, true], [336, 20, false], [337, 20, true], [63, 91, true]])
      compare(Layout.isAway(along, distance, 100, 200, 54, 36), away, along + " " + distance);
  }

  function test_dock_length() {
    compare(Layout.dockLength(["app", "divider", "app"], 50, 6), 152);
    compare(Layout.dockLength([], 50, 6), 12);
  }

  function test_on_pixel() {
    for (const [place, ratio, expected] of [[7.4, 1, 7], [7.5, 1, 8], [7, 1.5, 22 / 3], [8, 1.5, 8], [7.3, 2, 7.5], [-7, 1.5, -20 / 3]])
      near(Layout.onPixel(place, ratio), expected, place + " at " + ratio);
  }

  function test_surface_depth_is_whole_on_the_screen() {
    for (const [length, ratio, expected] of [[120.2, 1, 121], [121, 1, 121], [121, 1.5, 122], [122, 1.5, 122], [121, 1.25, 124], [121, 2, 121], [121, 1.1, 130], [121, 1 + 1 / 120, 121]])
      compare(Layout.surfaceDepth(length, ratio), expected, length + " at " + ratio);
  }

  function test_theme_size_is_never_enlarged() {
    for (const [length, ratio, expected] of [[16, 1, 48], [36, 1, 48], [48, 1, 48], [58, 1, 64], [36, 1.5, 64], [58, 1.5, 96], [36, 2, 96], [58, 2, 128], [150, 2, 512]])
      compare(Layout.themeSize(length, ratio), expected, length + " at " + ratio);
  }

  function test_edge_rect() {
    for (const [position, x, y, width, height] of [["bottom", 30, 165, 40, 25], ["top", 30, 10, 40, 25], ["left", 10, 30, 25, 40], ["right", 265, 30, 25, 40]])
      compare(Layout.edgeRect(position, 300, 200, 30, 40, 10, 25), {
                x: x,
                y: y,
                width: width,
                height: height
              }, position);
  }

  function test_united_rect() {
    const a = Layout.edgeRect("bottom", 300, 200, 50, 100, 0, 1), b = Layout.edgeRect("bottom", 300, 200, 120, 60, 0, 40);
    compare(Layout.unitedRect(a, b), Layout.edgeRect("bottom", 300, 200, 50, 130, 0, 40));
    compare(Layout.unitedRect(null, b), b);
    compare(Layout.unitedRect(a, null), a);
    compare(Layout.unitedRect(null, null), null);
  }

  // Screen 1000 long, bar 30, frame 8 or none.
  function test_reserved_start() {
    for (const [position, bar, length, frame, start] of [["bottom", "top", 1000, 0, 0], ["bottom", "top", 1000, 8, 0], ["bottom", "top", 984, 8, 8], ["bottom", "left", 962, 8, 30], ["bottom", "right", 962, 8, 8], ["left", "top", 970, 0, 30], ["left", "bottom", 970, 0, 0]])
      compare(Layout.reservedStart(position, bar, 1000, length, frame), start, position + " dock, " + bar + " bar");
  }
}
