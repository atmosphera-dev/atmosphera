import QtQuick
import QtTest
import "../../../Helpers/DockItems.js" as Items

TestCase {
  id: root
  name: "DockItems"

  readonly property var items: ["files", "separator:2", "zen-browser-bin", "separator:1"]

  // Fails for a separator, which no app may be looked up for.
  function resolve(appId) {
    verify(!Items.isSeparator(appId), "looked up " + appId);
    return ["zen", "zen.desktop"].includes(appId) ? "zen-browser-bin" : appId;
  }

  function test_is_separator() {
    for (const name of ["separator:1", "separator:42"])
      verify(Items.isSeparator(name), name);
    for (const name of ["separator", "separator:", "separator:0", "separator:01", "separator:x", "separator:1.desktop", "my-separator:1", "", null, undefined, 1])
      verify(!Items.isSeparator(name), String(name));
  }

  function test_apps() {
    compare(Items.apps(items), ["files", "zen-browser-bin"]);
    compare(Items.apps(["separator:1"]), []);
    compare(Items.apps(null), []);
  }

  function test_find() {
    compare(Items.find(items, "zen", resolve), "zen-browser-bin");
    compare(Items.find(items, "separator:1", resolve), "separator:1");
    compare(Items.find(items, "separator:3", resolve), "");
    compare(Items.find(items, "other", resolve), "");
    compare(Items.findApp(items, "zen", resolve), "zen-browser-bin");
    compare(Items.findApp(["separator:1"], "separator", resolve), "");
  }

  function test_new_separator() {
    compare(Items.newSeparator([]), "separator:1");
    compare(Items.newSeparator(null), "separator:1");
    compare(Items.newSeparator(items), "separator:3");
    compare(Items.newSeparator(["separator:3", "separator:1"]), "separator:2");
  }

  function test_keep_before() {
    compare(Items.keepBefore(items, "other", "separator:1", resolve), ["files", "separator:2", "zen-browser-bin", "other", "separator:1"]);
    compare(Items.keepBefore(items, "other", "", resolve), items.concat("other"));
    compare(Items.keepBefore(items, "separator:3", "separator:2", resolve), ["files", "separator:3", "separator:2", "zen-browser-bin", "separator:1"]);
    // What is there already moves, under its stored name
    compare(Items.keepBefore(items, "zen", "files", resolve), ["zen-browser-bin", "files", "separator:2", "separator:1"]);
    compare(Items.keepBefore(items, "separator:2", "", resolve), ["files", "zen-browser-bin", "separator:1", "separator:2"]);
    compare(Items.keepBefore(null, "separator:1", "", resolve), ["separator:1"]);
  }

  function test_place_at() {
    compare(Items.placeAt(items, "other", 0, resolve), ["other"].concat(items));
    compare(Items.placeAt(items, "other", 2, resolve), ["files", "separator:2", "other", "zen-browser-bin", "separator:1"]);
    // One that is there ends up at that place, whichever way it goes
    compare(Items.placeAt(items, "files", 2, resolve), ["separator:2", "zen-browser-bin", "files", "separator:1"]);
    compare(Items.placeAt(items, "separator:1", 1, resolve), ["files", "separator:1", "separator:2", "zen-browser-bin"]);
    compare(Items.placeAt(items, "zen", 2, resolve), items);
    for (const past of [3, 4, 99])
      compare(Items.placeAt(items, "zen", past, resolve), ["files", "separator:2", "separator:1", "zen-browser-bin"]);
    compare(Items.placeAt([], "separator:1", 5, resolve), ["separator:1"]);
  }

  function test_remove() {
    compare(Items.remove(items, "separator:2", resolve), ["files", "zen-browser-bin", "separator:1"]);
    compare(Items.remove(items, "zen", resolve), ["files", "separator:2", "separator:1"]);
    compare(Items.remove(items, "separator:3", resolve), items);
    compare(Items.remove(items, "", resolve), items);
  }

  function test_keep_app() {
    compare(Items.keepApp(items, "other", resolve), items.concat("other"));
    // Under its desktop file name, and only once
    compare(Items.keepApp(["files"], "zen", resolve), ["files", "zen-browser-bin"]);
    for (const name of ["zen", "zen-browser-bin", "Zen-Browser-Bin.desktop", "files"])
      compare(Items.keepApp(items, name, resolve), items, name);
    compare(Items.keepApp(items, "", resolve), items);
    compare(Items.keepApp(null, "other", resolve), ["other"]);
  }

  // A button that says Pin never unpins, and one that says Unpin never pins.
  function test_keep_and_remove_are_no_toggles() {
    for (const list of [["zen-browser-bin"], ["zen"], ["foo", "separator:1"], [], ["zen", "zen-browser-bin"]]) {
      for (const appId of ["zen", "zen-browser-bin"]) {
        const kept = Items.keepApp(list, appId, resolve), removed = Items.remove(list, appId, resolve);
        verify(Items.findApp(kept, appId, resolve) !== "", "kept " + list);
        compare(Items.keepApp(kept, appId, resolve), kept);
        compare(Items.findApp(removed, appId, resolve), "");
        compare(Items.remove(removed, appId, resolve), removed);
        compare([kept, removed].map(items => items.includes("foo")), [list.includes("foo"), list.includes("foo")]);
      }
    }
  }

  function test_add_separator_after() {
    compare(Items.addSeparatorAfter(items, "files", resolve), ["files", "separator:3", "separator:2", "zen-browser-bin", "separator:1"]);
    compare(Items.addSeparatorAfter(["files", "zen-browser-bin"], "zen", resolve), ["files", "zen-browser-bin", "separator:1"]);
    for (const gone of ["other", "separator:7", ""])
      compare(Items.addSeparatorAfter(items, gone, resolve), items, gone);
    compare(Items.addSeparatorAfter(null, "files", resolve), []);
  }

  function test_parse_position() {
    for (const [text, place] of [["1", 0], ["3", 2], ["5", 4], ["6", 4], ["99999999999999999999", 4], ["0", -1], ["-1", -1], ["01", -1], ["1.5", -1], ["1e3", -1], [" 1", -1], ["one", -1], ["", -1], [undefined, -1]])
      compare(Items.parsePosition(text, 4), place, "'" + text + "'");
    compare(Items.parsePosition("2", 0), 0);
  }

  function rows(...names) {
    return names.map(name => ({
      appId: name
    }));
  }

    function test_arranged() {
    compare(Items.arranged(items, rows("separator:1", "zen", "running", "files", "separator:2"), resolve), ["separator:1", "zen-browser-bin", "files", "separator:2"]);
  }

    // The taskbar shows no separators, and only some of the apps.
    function test_arranged_apps() {
    compare(Items.arrangedApps(items, rows("zen", "running", "files"), resolve), ["zen-browser-bin", "separator:2", "files", "separator:1"]);
    compare(Items.arrangedApps(["separator:1", "a", "b", "separator:2", "c"], rows("c", "b"), resolve), ["separator:1", "c", "b", "separator:2", "a"]);
    compare(Items.arrangedApps(items, [], resolve), items);
    compare(Items.arrangedApps(["a", "separator:1", "a"], rows("a"), resolve), ["a", "separator:1"]);
    compare(Items.arrangedApps(null, [], resolve), []);
  }
  }
