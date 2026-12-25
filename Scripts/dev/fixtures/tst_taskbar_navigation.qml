import QtTest
import "../../../Helpers/TaskbarNavigation.js" as Navigation

TestCase {
  id: root
  name: "TaskbarNavigation"

  function pin(id) {
    return {
      id: id,
      window: null
    };
  }

  function windowRow(id, isFocused) {
    return {
      id: id,
      window: {
        id: id,
        isFocused: isFocused === true
      }
    };
  }

  function next(rows, direction) {
    return Navigation.nextWindow(rows, direction)?.id ?? null;
  }

  function test_steps_past_pins() {
    const rows = [windowRow("a", true), pin("p"), windowRow("b"), pin("q")];
    compare(next(rows, 1), "b");
    compare(next(rows, -1), "b");
    compare(next([pin("p"), windowRow("a"), pin("q"), windowRow("b", true)], 1), "a");
  }

  function test_order_and_wrap() {
    const rows = [windowRow("a"), windowRow("b", true), windowRow("c")];
    compare(next(rows, 1), "c");
    compare(next(rows, -1), "a");
    compare(next([windowRow("c"), windowRow("a"), windowRow("b", true)], 1), "c");
    compare(next([windowRow("a", true), windowRow("b"), windowRow("c")], -1), "c");
  }

  function test_without_focus_starts_at_the_first_window() {
    compare(next([pin("p"), windowRow("a"), windowRow("b")], 1), "b");
    compare(next([pin("p"), windowRow("a"), windowRow("b"), windowRow("c")], -1), "c");
  }

  function test_few_windows() {
    compare(next([], 1), null);
    compare(next([pin("p")], 1), null);
    compare(next([pin("p"), windowRow("a", true)], 1), "a");
  }

  // niri IDs are strings that do not fit a JS number.
  function test_window_object_is_returned_as_is() {
    const rows = [windowRow("9223372036854775807", true), windowRow("9223372036854775806")];
    verify(Navigation.nextWindow(rows, 1) === rows[1].window);
  }
}
