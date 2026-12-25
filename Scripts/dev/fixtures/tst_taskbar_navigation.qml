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

  function running(id, isFocused) {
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
    const rows = [running("a", true), pin("p"), running("b"), pin("q")];
    compare(next(rows, 1), "b");
    compare(next(rows, -1), "b");
    compare(next([pin("p"), running("a"), pin("q"), running("b", true)], 1), "a");
  }

  function test_order_and_wrap() {
    const rows = [running("a"), running("b", true), running("c")];
    compare(next(rows, 1), "c");
    compare(next(rows, -1), "a");
    compare(next([running("c"), running("a"), running("b", true)], 1), "c");
    compare(next([running("a", true), running("b"), running("c")], -1), "c");
  }

  function test_without_focus_starts_at_the_first_window() {
    compare(next([pin("p"), running("a"), running("b")], 1), "b");
    compare(next([pin("p"), running("a"), running("b"), running("c")], -1), "c");
  }

  function test_few_windows() {
    compare(next([], 1), null);
    compare(next([pin("p")], 1), null);
    compare(next([pin("p"), running("a", true)], 1), "a");
  }

  // niri IDs are strings that do not fit a JS number.
  function test_window_object_is_returned_as_is() {
    const rows = [running("9223372036854775807", true), running("9223372036854775806")];
    verify(Navigation.nextWindow(rows, 1) === rows[1].window);
  }
}
