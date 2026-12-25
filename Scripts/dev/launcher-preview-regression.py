#!/usr/bin/env python3
"""Guest-only: the launcher preview shows the selected result, not its index."""
from qml_probe import bootstrap_fixture
from qml_tree import REPORT, TreeTest, main

UNITS = r'''
  Component.onCompleted: {
    const provider = {hasPreview: true, previewComponentPath: "./A.qml", getPreviewData: item => ({id: item.id})};
    const items = [{id: 1}, {id: 2}];
    const second = Selection.snapshot(items, 1, provider);
    check("the item at the index", [second.index, second.item], [1, {id: 2}]);
    for (const index of [-1, 2])
      check("nothing at " + index, Selection.snapshot(items, index, provider).item, null);
    check("each publication is new", Selection.snapshot(items, 1, provider) === second, false);
    check("previewable", [Selection.previewable(second, true), Selection.previewable(second, false), Selection.previewable(undefined, true),
                          Selection.previewable(Selection.snapshot([], -1, provider), true), Selection.previewable(Selection.snapshot(items, 0, null), true),
                          Selection.previewable(Selection.snapshot(items, 0, {hasPreview: false}), true)],
          [true, false, false, false, false, false]);
    check("preview path", [Selection.previewPath(second), Selection.previewPath(undefined), Selection.previewPath(Selection.snapshot(items, 0, null))],
          ["./A.qml", "", ""]);
    check("preview data", [Selection.previewData(second), Selection.previewData(Selection.snapshot(items, 0, {})), Selection.previewData(Selection.snapshot([], -1, provider))],
          [{id: 2}, {id: 1}, null]);
    check("same preview", [Selection.samePreview({a: 1}, {a: 1}), Selection.samePreview({a: 1}, {a: 2}), Selection.samePreview({a: 1}, {a: 1, b: undefined}),
                           Selection.samePreview(null, undefined), Selection.samePreview(null, {})], [true, false, false, true, false]);
    finish();
  }
'''

# The real launcher core and preview, with a provider this test controls.
CORE = r'''import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Launcher

ShellRoot {
  id: root
  property var published: []
''' + REPORT + r'''
  function row(id, text) { return {id: id, name: id, provider: provider, preview: text, isImage: false}; }
  function shown() { return preview.item ? (preview.item.currentItem ? preview.item.currentItem.text : null) : "unloaded"; }
  QtObject {
    id: provider
    property var launcher: null
    property bool hasPreview: true
    property string previewComponentPath: Quickshell.shellDir + "/PreviewA.qml"
    property string supportedLayouts: "list"
    property var rows: []
    property var during: null
    property bool broken: false
    property bool canDeleteItem: true
    function handleCommand(query) { return query.startsWith(">test"); }
    function getResults() { return rows; }
    function getPreviewData(item) {
      if (broken)
        throw new Error("broken provider");
      const action = during;
      during = null;
      if (action)
        action();
      return {text: item.preview};
    }
  }
  LauncherCore {
    id: core
    width: 500
    height: 500
    onSelectionChanged: root.published.push(selection.item ? selection.item.preview + "@" + (selection.activeProvider === provider) : null)
  }
  LauncherPreview {
    id: preview
    active: core.selection.item !== null
    selection: core.selection
  }
  function refresh(rows) { provider.rows = rows; published = []; core.updateResults(); }
  property int changes: 0
  property string activated: ""
  // Each step's checks see what the step before it did, once the shell has settled.
  property var steps: [
    () => {
      provider.rows = [row("a", "first"), row("b", "second"), row("c", "third")];
      core.providers = [provider];
      core.isOpen = true;
      core.openReady = true;
      core.searchText = ">test";
    },
    () => { check("the first result", shown(), "first"); core.selectNext(); },
    () => { check("navigation", shown(), "second"); refresh([row("a", "first"), row("c", "third")]); },
    () => {
      check("a new result at the same index", [core.selectedIndex, shown()], [1, "third"]);
      check("one coherent publication per refresh", published, ["third@true"]);
      refresh([row("a", "first"), row("c", "third, edited")]);
    },
    () => {
      check("new data for the same result", shown(), "third, edited");
      changes = preview.item.changes;
      refresh([row("a", "first"), row("c", "third, edited")]);
    },
    () => {
      check("an unchanged result is not reloaded", preview.item.changes, changes);
      // The provider changes the selection while it describes the old one.
      provider.during = () => core.selectFirst();
      refresh([row("a", "first"), row("c", "stale")]);
    },
    () => {
      check("an outdated description is not shown", [core.selectedIndex, shown()], [0, "first"]);
      check("the outdated description never reached the preview", preview.item.changes, changes + 1);
      provider.broken = true;
      refresh([row("a", "unreadable")]);
    },
    () => {
      check("a failed description shows nothing", shown(), null);
      provider.broken = false;
      provider.previewComponentPath = Quickshell.shellDir + "/PreviewB.qml";
      refresh([row("a", "for B")]);
    },
    () => { check("another preview component", [preview.item.kind, shown()], ["B", "for B"]); refresh([]); },
    () => {
      check("no results", [core.selection.item, shown()], [null, "unloaded"]);
      refresh([row("a", "first"), row("b", "second")]);
    },
    () => {
      provider.rows[0].onActivate = () => activated = core.selection.item.preview;
      core.activate();
      check("activation uses the shown result", [shown(), activated], ["first", "first"]);
      core.isOpen = false;
      published = [];
      core.isOpen = true;
      check("reopening starts without a selection", published[0], null);
      core.isOpen = false;
    }
  ]
  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      if (steps.length > 0)
        return steps.shift()();
      stop();
      finish();
    }
  }
}
'''


class LauncherPreviewTest(TreeTest):
    def test_rules(self):
        tree = self.tree()
        tree.product("Modules/Panels/Launcher/Helpers")
        tree.shell('import "Modules/Panels/Launcher/Helpers/LauncherSelection.js" as Selection', UNITS)
        self.assertShellPasses(tree)

    def test_preview_follows_the_selected_result(self):
        tree = self.tree()
        tree.product("Commons", "Helpers", "Modules", "Services", "Widgets", "Assets", "Configs", "Shaders", "Bindings", "Portals",
                     "Scripts/python", "Scripts/bash", "VERSION", "CHANGELOG.md")
        for kind in "AB":
            tree.write(f"Preview{kind}.qml", 'import QtQuick\nItem { property string kind: "%s"; property int changes: 0; '
                       "property var currentItem: null; onCurrentItemChanged: changes++ }" % kind)
        tree.write("shell.qml", bootstrap_fixture(CORE))
        self.assertShellPasses(tree, seconds=60, session=True)


if __name__ == "__main__":
    main()
