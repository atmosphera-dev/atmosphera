import QtQuick
import QtTest
import "../../../Helpers/DockModel.js" as Dock

TestCase {
  id: root
  name: "DockModel"

  readonly property var here: ({
                                 name: "here"
                               })
  readonly property var there: ({
                                  name: "there"
                                })

  function windowOf(appId, title, screen) {
    return {
      appId: appId,
      title: title,
      screens: [screen || here]
    };
  }

  function resolve(appId) {
    return appId === "zen" ? "zen-browser-bin" : appId;
  }

  function build(windows, pins, pinnedStatic, onlySameOutput) {
    const shown = windows.filter(toplevel => Dock.showsWindow(toplevel, onlySameOutput, here));
    return Dock.buildRows(shown, pins, pinnedStatic, resolve, appId => "Name of " + appId);
  }

  function summary(rows) {
    return rows.map(row => [row.type, row.appId, row.title, row.toplevels.length]);
  }

  function test_shows_window() {
    const remote = windowOf("app", "", there);
    verify(!Dock.showsWindow(null, false, here));
    verify(Dock.showsWindow(remote, false, here));
    verify(!Dock.showsWindow(remote, true, here));
    verify(Dock.showsWindow(windowOf("app", ""), true, here));
    verify(Dock.showsWindow({
                              appId: "no screen list"
                            }, true, here));
  }

  function pinOrders() {
    return [
          {
            tag: "running first",
            pinnedStatic: false
          },
          {
            tag: "pins first",
            pinnedStatic: true
          }
        ];
  }

  function test_remote_window_keeps_the_local_launcher_data() {
    return pinOrders();
  }

  // The app runs on another output only, so this dock still offers its launcher.
  function test_remote_window_keeps_the_local_launcher(data) {
    const rows = build([windowOf("zen", "Remote", there)], ["zen-browser-bin"], data.pinnedStatic, true);
    compare(summary(rows), [["pinned", "zen-browser-bin", "Name of zen-browser-bin", 0]]);
  }

  function test_alias_window_carries_its_pin_data() {
    return pinOrders();
  }

  // An alias window takes its pin's identity whichever pass reaches it first.
  function test_alias_window_carries_its_pin(data) {
    const rows = build([windowOf("zen", "Page")], ["zen-browser-bin"], data.pinnedStatic, true);
    compare(summary(rows), [["pinned-running", "zen-browser-bin", "Page", 1]]);
  }

  function test_row_order() {
    const windows = [windowOf("other", "Other"), windowOf("zen", "Page")];
    compare(build(windows, ["files", "zen-browser-bin"], false, true).map(row => row.appId), ["other", "zen-browser-bin", "files"]);
    compare(build(windows, ["files", "zen-browser-bin"], true, true).map(row => row.appId), ["files", "zen-browser-bin", "other"]);
  }

  function test_repeated_pin_has_one_launcher() {
    compare(build([], ["files", "files"], false, true).length, 1);
  }

  function test_group_holds_every_window() {
    const first = windowOf("zen", "First"), second = windowOf("zen", "Second");
    const rows = Dock.groupRows(build([first, second, windowOf("other", " ")], ["zen-browser-bin", "files"], false, true), second);
    compare(summary(rows), [["pinned-running", "zen-browser-bin", "Second", 2], ["running", "other", " ", 1], ["pinned", "files", "Name of files", 0]]);
    compare(rows[0].toplevel, second);
    compare(rows[2].toplevel, null);
  }

  function test_primary_window() {
    const first = windowOf("a", ""), second = windowOf("a", "");
    compare(Dock.primaryWindow([first, second], second), second);
    compare(Dock.primaryWindow([first, second], windowOf("b", "")), first);
    compare(Dock.primaryWindow([], first), null);
  }

  function test_row_keys_tell_unpinned_windows_apart() {
    const rows = build([windowOf("app", "1"), windowOf("app", "2")], ["files"], false, true);
    compare(Dock.rowKey(rows[0], false), rows[0].toplevel);
    verify(Dock.rowKey(rows[0], false) !== Dock.rowKey(rows[1], false));
    compare(Dock.rowKey(rows[0], true), "app");
    compare(Dock.rowKey(rows[2], false), "files");
    compare(Dock.rowKey(null, false), null);
  }

  function test_order_survives_updates() {
    const rows = ["a", "b", "c"].map(appId => ({
      type: "pinned",
      appId: appId
    }));
    compare(Dock.sortRows(rows, [], false).map(row => row.appId), ["a", "b", "c"]);
    compare(Dock.sortRows(rows, ["c", "gone", "a"], false).map(row => row.appId), ["c", "a", "b"]);
    compare(Dock.reconcileOrder(["c", "gone", "a"], rows, false), ["c", "a", "b"]);
    compare(Dock.reconcileOrder([], rows, false), ["a", "b", "c"]);
  }

  function test_move_row() {
    const rows = ["a", "b", "c"];
    compare(Dock.moveRow(rows, 0, 2), ["b", "c", "a"]);
    compare(rows, ["a", "b", "c"]);
    for (const [from, to] of [[1, 1], [-1, 0], [0, 3]])
      compare(Dock.moveRow(rows, from, to), rows);
  }

  function test_cycles_of_closed_groups_are_dropped() {
    compare(Dock.keepCycles({
                              a: 2,
                              gone: 1
                            }, [
                              {
                                appId: "a"
                              },
                              {
                                appId: "b"
                              }
                            ]), {
              a: 2
            });
  }

  function test_launcher_counts_as_an_item() {
    compare(Dock.itemCount([], true), 1);
    compare(Dock.itemCount([], false), 0);
    compare(Dock.itemCount([1, 2], true), 3);
  }
}
