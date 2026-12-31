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
    const rows = Dock.groupRows(build([first, second, windowOf("other", " ")], ["zen-browser-bin", "files"], false, true), [second, first]);
    compare(summary(rows), [["pinned-running", "zen-browser-bin", "Second", 2], ["running", "other", " ", 1], ["pinned", "files", "Name of files", 0]]);
    compare(rows[0].toplevel, second);
    compare(rows[2].toplevel, null);
  }

  function test_note_active() {
    const first = windowOf("a", ""), second = windowOf("b", ""), closed = windowOf("c", "");
    const open = [first, second];
    compare(Dock.noteActive(null, null, open), []);
    let recency = Dock.noteActive([closed, first], second, open);
    compare(recency.map(toplevel => toplevel.appId), ["b", "a"]);
    recency = Dock.noteActive(recency, first, open);
    compare(recency.map(toplevel => toplevel.appId), ["a", "b"]);
    compare(Dock.noteActive(recency, first, open).length, 2);
    compare(Dock.noteActive(recency, null, open).map(toplevel => toplevel.appId), ["a", "b"]);
  }

  function test_recent_window() {
    const first = windowOf("a", ""), second = windowOf("a", ""), other = windowOf("b", "");
    verify(Dock.recentWindow([first, second], [other, second, first]) === second);
    verify(Dock.recentWindow([first, second], [other]) === first);
    verify(Dock.recentWindow([first, second], null) === first);
    compare(Dock.recentWindow([], [first]), null);
  }

  function test_next_window() {
    const windows = ["1", "2", "3"].map(title => windowOf("a", title)), other = windowOf("b", "");
    const title = (active, recency) => Dock.nextWindow(windows, active, recency).title;
    compare(title(other, [other, windows[1], windows[0]]), "2");
    compare(title(null, []), "1");
    compare(title(windows[0], [windows[0], windows[2]]), "2");
    compare(title(windows[1], []), "3");
    compare(title(windows[2], []), "1");
    verify(Dock.nextWindow([other], other, [other]) === other);
    compare(Dock.nextWindow([], other, [other]), null);
  }

  // Closing a window neither renumbers the others nor frees its number.
  function test_window_numbers() {
    const first = windowOf("a", ""), second = windowOf("a", ""), third = windowOf("a", "");
    let numbers = Dock.numberWindows(null, [first, second]);
    compare([first, second].map(toplevel => numbers.byWindow.get(toplevel)), [1, 2]);
    numbers = Dock.numberWindows(numbers, [first]);
    compare(numbers.byWindow.size, 1);
    numbers = Dock.numberWindows(numbers, [third, first]);
    compare([first, third].map(toplevel => numbers.byWindow.get(toplevel)), [1, 3]);
  }

  function test_row_ids() {
    const windows = [windowOf("app", "1"), windowOf("app", "2"), windowOf("zen", "")];
    const rows = build(windows, ["zen-browser-bin", "files"], false, true);
    const windowId = toplevel => windows.indexOf(toplevel);
    compare(rows.map(row => Dock.rowId(row, false, windowId)), ["window:0", "window:1", "window:2", "app:files"]);
    compare(Dock.groupRows(rows, []).map(row => Dock.rowId(row, true, windowId)), ["app:app", "app:zen-browser-bin", "app:files"]);
  }

  function test_order_sections() {
    const rows = [["running", "x"], ["pinned", "b"], ["running", "y"], ["pinned-running", "a"]].map(([type, appId]) => ({
      type: type,
      appId: appId
    }));
    compare(Dock.orderSections(rows, ["a", "b"], true).map(row => row.appId), ["a", "b", "x", "y"]);
    verify(Dock.orderSections(rows, ["a", "b"], false) === rows);
    compare(rows[0].appId, "x");
  }

  readonly property var separated: ["separator:2", "files", "separator:1", "zen-browser-bin"]

  function test_separator_rows_data() {
    return [
          {
            tag: "pins first",
            pinnedStatic: true,
            expected: ["separator:2", "files", "separator:1", "zen-browser-bin", "other"]
          },
          {
            tag: "running first",
            pinnedStatic: false,
            expected: ["other", "zen-browser-bin", "separator:2", "files", "separator:1"]
          }
        ];
  }

  // A row of its own in its place, that no window belongs to and no name is looked up for.
  function test_separator_rows(data) {
    const asked = [], windows = [windowOf("other", "Other"), windowOf("zen", "Page")];
    const lookup = appId => {
      asked.push(appId);
      return resolve(appId);
    };
    const rows = Dock.buildRows(windows, separated, data.pinnedStatic, lookup, lookup);
    compare(rows.map(row => row.appId), data.expected);
    const line = rows.find(row => row.appId === "separator:1");
    compare([line.type, line.title, line.toplevel, line.toplevels], ["separator", "", null, []]);
    verify(!asked.some(appId => appId.startsWith("separator")), String(asked));
    const grouped = Dock.groupRows(rows, []);
    compare(grouped.map(row => row.type), rows.map(row => row.type));
    compare(grouped.map(row => Dock.rowId(row, true, null)).filter(id => id.startsWith("separator")), ["separator:2", "separator:1"]);
    compare(Dock.rowId(line, false, null), "separator:1");
    compare(Dock.rowKey(line, false), "separator:1");
  }

  function test_repeated_separator_has_one_row() {
    compare(build([], ["separator:1", "files", "separator:1"], true, true).length, 2);
  }

  // Where running apps stand among the kept ones, a new separator follows the item before it.
  function test_place_separators() {
    const place = (shown, items, order) => Dock.placeSeparators(shown.map(name => ({
      type: name.startsWith("separator") ? "separator" : "pinned",
      appId: name
    })), items, order).map(row => row.appId);
    const items = ["a", "separator:1", "separator:2", "b"];
    compare(place(["b", "x", "a", "separator:1", "separator:2"], items, ["b", "x", "a"]), ["b", "x", "a", "separator:1", "separator:2"]);
    compare(place(["b", "a", "x", "separator:1", "separator:2"], items, null), ["b", "a", "separator:1", "separator:2", "x"]);
    // After every window of its app
    compare(place(["a", "a", "b", "separator:1"], ["a", "separator:1", "b"], []), ["a", "a", "separator:1", "b"]);
    compare(place(["a", "separator:1"], ["separator:1", "a"], ["a"]), ["separator:1", "a"]);
    // One with a place keeps it
    compare(place(["separator:1", "b", "a", "separator:2"], items, ["separator:1", "b", "a"]), ["separator:1", "separator:2", "b", "a"]);
  }

  // The places of the kept rows get them in their items' new order; the others stay.
  function test_follow_items() {
    const follow = (shown, known, items) => Dock.followItems(shown.map(name => ({
      type: name === "x" ? "running" : "pinned",
      appId: name
    })), known, items).map(row => row.appId);
    compare(follow(["b", "x", "a", "c"], ["a", "b", "c"], ["c", "a", "b"]), ["c", "x", "a", "b"]);
    // Only a new order does that, not another app or one less
    compare(follow(["b", "x", "a"], ["a", "b"], ["a", "b"]), ["b", "x", "a"]);
    compare(follow(["b", "x", "a", "c"], ["a", "b"], ["a", "b", "c"]), ["b", "x", "a", "c"]);
    compare(follow(["b", "x", "a"], ["a", "c", "b"], ["a", "b"]), ["b", "x", "a"]);
    compare(follow(["b", "x", "a"], [], ["a", "b"]), ["b", "x", "a"]);
  }

  function test_new_items_show_at_their_place() {
    // "x" and "y" run and aren't kept, "n" and "m" are new. "n" runs where it is shown already.
    const follow = (shown, known, items) => Dock.followItems(shown.split("").map(name => ({
      type: "xy".includes(name) ? "running" : name === "=" ? "separator" : "pinned",
      appId: name
    })), known.split(""), items.split("")).map(row => row.appId).join("");
    for (const [shown, known, items, expected, what] of [["xabn", "ab", "anb", "xanb", "one that doesn't run"], ["nxab", "ab", "anb", "xanb", "one that runs"], ["xaybn", "ab", "anb", "xanyb", "right after the one before it"], ["xabn", "ab", "nab", "nxab", "the first one"], ["xab=", "ab", "a=b", "xa=b", "a separator"], ["xabnm", "ab", "anmb", "xanmb",
                                                                                                                                                                                                                                                                                                                                 "two at once"], ["xabnm", "ab", "nabm",
                                                                                                                                                                                                                                                                                                                                                  "nxabm", "one at a place and one at the end"],
                                                         // Only added at the end
                                                         ["nxab", "ab", "abn", "nxab", "a running app that is simply kept"], ["xabn", "ab", "abn", "xabn", "one that doesn't run"], ["xab", "", "ab", "xab", "the first look"], ["nxab", "", "nab", "nxab", "the first look at three"],
                                                         // Its neighbours are shown the other way round, so the list decides
                                                         ["bxan", "ab", "anb", "axnb", "between neighbours in another order"], ["bxa=", "ab", "a=b", "ax=b", "a separator there"], ["bxan", "ab", "bna", "bnxa", "the list's own order is that"]])
      compare(follow(shown, known, items), expected, what);
  }

  function test_windows_of_an_app_keep_their_order() {
    const rows = [].concat(...["a", "b", "c"].map(app => [1, 2, 3, 4].map(number => ({
      type: "pinned-running",
      appId: app,
      title: app + number
    }))));
    const wanted = ["c", "a", "b"].map(app => [1, 2, 3, 4].map(number => app + number).join(" ")).join(" ");
    compare(Dock.followItems(rows, ["a", "b", "c"], ["c", "a", "b"]).map(row => row.title).join(" "), wanted);
    compare(Dock.orderSections(rows, ["c", "a", "b"], true).map(row => row.title).join(" "), wanted);
  }

  // Whatever the app is called while it runs, and for all of its windows.
  function test_an_app_kept_while_it_runs_stays() {
    const windows = [windowOf("zen", "1"), windowOf("other", ""), windowOf("zen", "2")];
    for (const grouped of [true, false]) {
      const show = (pins, order) => Dock.sortRows(build(windows, pins, false, true), order, grouped);
      const order = Dock.reconcileOrder([], show([], []), grouped);
      const kept = show(["files", "zen-browser-bin"], order);
      compare(kept.map(row => row.appId), ["zen-browser-bin", "zen-browser-bin", "other", "files"], "grouped " + grouped);
      compare(show(["files", "zen-browser-bin"], Dock.reconcileOrder([], kept, grouped)).map(row => row.title), kept.map(row => row.title));
    }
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

  function entryIds(types, options) {
    const rows = types.map((type, index) => ({
      id: type + index,
      type: type
    }));
    return Dock.entries(rows, options).map(entry => entry.id);
  }

  function test_entries() {
    const mixed = ["pinned", "pinned-running", "running"];
    compare(entryIds(mixed, {}), ["pinned0", "pinned-running1", "running2"]);
    compare(entryIds(mixed, {
                       pinnedStatic: true
                     }), ["pinned0", "pinned-running1", "divider", "running2"]);
    for (const oneGroup of [["pinned", "pinned-running"], ["running", "running"], []])
      verify(!entryIds(oneGroup, {
                         pinnedStatic: true
                       }).includes("divider"));
    compare(entryIds(["running"], {
                       showLauncher: true,
                       launcherPosition: "start"
                     }), ["launcher", "running0"]);
    compare(entryIds(["running"], {
                       showLauncher: true,
                       launcherPosition: "end"
                     }), ["running0", "launcher"]);
    compare(entryIds([], {
                       showLauncher: true,
                       pinnedStatic: true
                     }), ["launcher"]);
  }

  function test_entries_with_separators() {
    const entries = (types, pinnedStatic) => Dock.entries(types.map((type, index) => ({
      id: type + index,
      type: type
    })), {
      pinnedStatic: pinnedStatic
    }).map(entry => entry.kind);
    compare(entries(["separator", "pinned", "running"], true), ["separator", "app", "divider", "app"]);
    // Never two lines side by side there
    compare(entries(["pinned", "separator", "running"], true), ["app", "separator", "closed", "app"]);
    compare(entries(["separator", "separator", "running"], true), ["separator", "separator", "closed", "app"]);
    compare(entries(["pinned", "separator"], true), ["app", "separator"]);
    compare(entries(["running", "separator", "running"], false), ["app", "separator", "app"]);
  }

  function test_entries_carry_their_row() {
    const row = {
      id: "app:one",
      type: "running"
    };
    const list = Dock.entries([row], {
                                showLauncher: true
                              });
    compare(list.map(entry => entry.kind), ["app", "launcher"]);
    verify(list[0].row === row);
    compare(list[1].row, null);
  }

  // "L" is the launcher, "|" the divider and "-" a closed one, "=" and "+" are
  // separators, a capital is a kept app and a small letter another running one.
  function row(text) {
    const kinds = {
      "L": "launcher",
      "|": "divider",
      "-": "closed",
      "=": "separator",
      "+": "separator"
    };
    return text.split("").map(id => ({
      id: "|-".includes(id) ? "divider" : id,
      kind: kinds[id] ?? "app",
      row: "L|-".includes(id) ? null : {
                                  type: kinds[id] ?? (id === id.toLowerCase() ? "running" : id < "D" ? "pinned" : "pinned-running")
                                }
    }));
  }

    function test_drag_range() {
    for (const [text, index, first, last] of [["LAB|c", 1, 1, 2], ["LAB|c", 2, 1, 2], ["LAB|c", 4, 1, 4], ["A|bcL", 2, 0, 3], ["abcL", 1, 0, 2], ["ABL", 0, 0, 1],
    // A separator moves like an app, among the kept ones only
    ["LA=B|c", 1, 1, 3], ["LA=B|c", 2, 1, 3], ["LA=B|c", 5, 1, 5], ["A=-bc", 1, 0, 1], ["A=-bc", 3, 0, 4], ["=+", 0, 0, 1]])
    compare(Dock.dragRange(row(text), index), {
    first: first,
    last: last
  }, text + " from " + index);
  }

    function test_drop_action() {
    const text = "LAE|bc";
    for (const [from, to, action] of [[1, 2, "move"], [2, 1, "move"], [1, 1, ""], [4, 5, "move"], [5, 4, "move"], [4, 4, ""], [4, 1, "keep"], [4, 2, "keep"], [4, 3, "keep"], [5, 3, "keep"], [0, 1, ""], [3, 1, ""], [4, -1, ""], [-1, 2, ""]])
    compare(Dock.dropAction(row(text), from, to, false), action, from + " to " + to);
    // Out of the dock only a kept app does something, wherever along it that is
    for (const [from, action] of [[1, "remove"], [2, "remove"], [4, ""], [0, ""], [3, ""]]) {
    for (const to of [from, 1, 5])
    compare(Dock.dropAction(row(text), from, to, true), action, from + " away at " + to);
  }
    // A separator is moved and removed like a kept app, past apps and other separators
    for (const [from, to, away, action] of [[0, 1, false, "move"], [1, 3, false, "move"], [3, 0, false, "move"], [1, 1, false, ""], [1, 1, true, "remove"], [5, 1, false, "keep"], [5, 3, false, "keep"], [5, 4, false, "keep"], [5, 5, false, ""], [5, 6, false, "move"]])
    compare(Dock.dropAction(row("A=B+-cd"), from, to, away), action, from + " to " + to + " " + away);
    // One mixed row has nothing to drop to keep
    compare(Dock.dropAction(row("abC"), 0, 2, false), "move");
  }

    // As text again, "-" for what takes no room.
    function preview(text, from, to, action, keepGap) {
    return Dock.dragPreview(row(text), from, to, action, keepGap).map(entry => entry.kind === "closed" ? "-" : entry.id === "divider" ? "|" : entry.id).join("");
  }

    function test_drag_preview() {
    for (const [text, from, to, action, expected] of [["LAB|c", 1, 1, "", "LAB|c"], ["LAB|c", 1, 2, "move", "LBA|c"], ["LAB|cd", 4, 2, "keep", "LAcB|d"], ["LAB|cd", 4, 3, "keep", "LABc|d"],
    // The last one of a group takes the divider with it
    ["LAB|c", 4, 3, "keep", "LABc-"], ["LAB|c", 1, 1, "remove", "L-B|c"], ["LA|c", 1, 1, "remove", "L--c"], ["A|cL", 0, 0, "remove", "--cL"], ["ABL", 1, 1, "remove", "A-L"], ["A|b", 2, 0, "", "A|b"]])
    compare(preview(text, from, to, action), expected, text + " " + action + " " + from + " to " + to);
    // Whether there is a divider depends on what the drop would put before it
    for (const [text, from, to, action, expected] of [["A=-c", 1, 0, "move", "=A|c"], ["=A|c", 0, 1, "move", "A=-c"], ["A=-c", 1, 1, "remove", "A-|c"], ["A=-cd", 3, 2, "keep", "A=c|d"], ["A=-cd", 3, 1, "keep", "Ac=-d"], ["A=B|c", 2, 2, "remove", "A=--c"], ["=-c", 0, 0, "remove", "--c"], ["A=-c", 3, 3, "", "A=-c"], ["A=+-c", 0, 2, "move", "=+A|c"]])
    compare(preview(text, from, to, action), expected, text + " " + action + " " + from + " to " + to);
    // Where the icon has no other place its gap stays, under the pointer
    for (const [text, from, to, expected] of [["LAB|c", 1, 1, "LAB|c"], ["LAB|c", 1, 2, "LBA|c"], ["LA|c", 1, 1, "LA|c"]])
    compare(preview(text, from, to, "remove", true), expected, text + " kept open from " + from + " to " + to);
    const list = row("A|b");
    compare(Dock.dragPreview(list, 0, 0, "remove").map(entry => entry.id), ["A", "divider", "b"]);
    compare(list.map(entry => entry.kind), ["app", "divider", "app"]);
  }

    function does(items) {
    return items.map(item => item.does).join(" ");
  }

    function test_app_menu() {
    const one = [windowOf("app", "First")], two = one.concat(windowOf("app", "Second"));
    for (const [windows, options, expected] of [[[],
    {},
    "keep"], [[],
    {
    kept: true,
    grouped: true
  },
    "remove add-separator"], [one,
    {},
    "focus keep close"], [one,
    {
    kept: true,
    grouped: true,
    style: "list"
  },
    "focus remove add-separator close"], [two,
    {
    grouped: true
  },
    "show show separator focus keep close-all"], [two,
    {
    kept: true,
    grouped: true,
    style: "extended"
  },
    "show show separator focus remove add-separator close-all"], [two,
    {
    grouped: true,
    style: "list"
  },
    "show show"], [two,
    {
    style: "list"
  },
    "focus keep close"]])
    compare(does(Dock.appMenu(windows, options)), expected, windows.length + " " + JSON.stringify(options));
    const listed = Dock.appMenu(two, {
    grouped: true
  });
    verify(listed[0].window === two[0] && listed[1].window === two[1]);
  }

    // Below everything else, and not in a mere list of windows
    function test_app_menu_shortcuts() {
    const shortcuts = [
    {
    name: "New Window"
  },
    {
    name: "Private"
  }
    ];
    const windows = [windowOf("app", "First"), windowOf("app", "Second")];
    const items = Dock.appMenu([], {
    kept: true,
    shortcuts: shortcuts
  });
    compare(does(items), "remove add-separator shortcut shortcut");
    verify(items[2].shortcut === shortcuts[0] && items[3].shortcut === shortcuts[1]);
    compare(does(Dock.appMenu(windows, {
    grouped: true,
    shortcuts: shortcuts
  })), "show show separator focus keep close-all shortcut shortcut");
    compare(does(Dock.appMenu(windows, {
    grouped: true,
    style: "list",
    shortcuts: shortcuts
  })), "show show");
  }

    // Only one mode hides. What was stored for another one, or is unknown, stays.
    function test_hides() {
    for (const [displayMode, hides] of [["auto_hide", true], ["always_visible", false], ["exclusive", false], ["something", false], [undefined, false]])
    compare(Dock.hides(displayMode), hides, String(displayMode));
  }

    // Each item says what the click will do
    function test_dock_menu() {
    for (const [dockType, displayMode, magnification, expected] of [["floating", "auto_hide", true, "hiding-off magnification-off dock-settings"], ["floating", "exclusive", false, "hiding-on magnification-on dock-settings"], ["floating", "always_visible", true, "hiding-on magnification-off dock-settings"], ["attached", "auto_hide", true, "dock-settings"]])
    compare(does(Dock.dockMenu({
    dockType: dockType,
    displayMode: displayMode,
    magnification: magnification
  })), expected, [dockType, displayMode, magnification].join(" "));
  }

    function test_separator_menu() {
    compare(does(Dock.separatorMenu({
    dockType: "floating",
    displayMode: "auto_hide",
    magnification: true
  })), "remove-separator hiding-off magnification-off dock-settings");
    compare(does(Dock.separatorMenu({
    dockType: "attached"
  })), "remove-separator dock-settings");
  }

    function starting(counts) {
    return Object.keys(counts).map(appId => ({
    appId: appId,
    windows: counts[appId]
  }));
  }

    function test_still_starting() {
    // Apps with their windows at the start, windows open now, apps left
    for (const [apps, open, left] of [[
    {
    a: 0,
    b: 0
  },
    {},
    {
    a: 0,
    b: 0
  }
    ], [
    {
    a: 0,
    b: 0
  },
    {
    b: 1,
    other: 3
  },
    {
    a: 0
  }
    ],
    // It ran already, somewhere else
    [
    {
    a: 2
  },
    {
    a: 2
  },
    {
    a: 2
  }
    ], [
    {
    a: 2
  },
    {
    a: 3
  },
    {}
    ],
    // One of those closes before the new one opens
    [
    {
    a: 2
  },
    {
    a: 1
  },
    {
    a: 1
  }
    ]])
    compare(Dock.stillStarting(starting(apps), appId => open[appId] ?? 0), starting(left), JSON.stringify([apps, open]));
  }

    function test_window_title() {
    const first = windowOf("app", "First"), second = windowOf("app", "Second");
    const row = {
    appId: "app",
    name: "App",
    toplevels: [first, second]
  };
    compare(Dock.windowTitle(row, [second]), "Second");
    for (const title of ["", "  ", "Loading..."]) {
    second.title = title;
    compare(Dock.windowTitle(row, [second]), "App");
  }
    compare(Dock.windowTitle({
    appId: "app",
    toplevels: []
  }, []), "app");
  }

    function test_indicator_style() {
    for (const [windows, active, style, showInactive, expected] of [[0, false, "dots", true, ""], [1, false, "dots", false, ""], [1, false, "dots", true, "single"], [1, true, "number", false, "single"], [2, false, "dots", false, "dots"], [2, false, "number", false, "number"], [2, false, "single", false, ""], [2, false, "single", true, "single"], [2, true,
    "single", false, "single"]])
    compare(Dock.indicatorStyle(windows, active, style, showInactive), expected, [windows, active, style, showInactive].join(" "));
  }

    function test_visible_dots() {
    for (const [count, focused, first, shown, before, after] of [[3, 1, 0, 3, false, false], [8, 0, 0, 5, false, true], [8, 4, 2, 5, true, true], [8, 7, 3, 5, true, false], [8, -1, 0, 5, false, true]])
    compare(Dock.visibleDots(count, focused, 5), {
    first: first,
    count: shown,
    before: before,
    after: after
  });
  }

    function test_launcher_widget() {
    const launcher = {
    id: "Launcher",
    icon: "rocket"
  };
    const found = Dock.launcherWidget({
    left: [
    {
    id: "Clock"
  }
    ],
    right: [
    {
    id: "Tray"
  },
    launcher]
  });
    compare([found.section, found.index, found.settings.icon], ["right", 1, "rocket"]);
    for (const none of [null,
    {}
    ])
    compare(Dock.launcherWidget(none).index, -1);
  }

    function test_launcher_look() {
    const look = dock => {
    const found = Dock.launcherLook(dock);
    return [found.icon, found.color, found.distroLogo];
  };
    // Without an icon of its own: the logo, whatever the bar's button shows
    compare(look({
    launcherIcon: "",
    launcherIconColor: "none",
    launcherUseDistroLogo: false
  }), ["", "none", false]);
    compare(look({}), ["", "none", false]);
    compare(look({
    launcherIcon: "star",
    launcherIconColor: "primary"
  }), ["star", "primary", false]);
    compare(look({
    launcherIcon: "star",
    launcherUseDistroLogo: true
  }), ["star", "none", true]);
  }
  }
