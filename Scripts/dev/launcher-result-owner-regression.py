#!/usr/bin/env python3
"""Guest-only: a launcher row belongs to the provider that produced it, also when its id is used twice."""
from qml_probe import bootstrap_fixture
from qml_tree import REPORT, TreeTest, main

IMPORTS = '''import "Modules/Panels/Launcher/Helpers/LauncherResults.js" as Results
import "Modules/Panels/Launcher/Helpers/LauncherSelection.js" as Selection'''

UNITS = r'''
  function keys(rows, providers) { return Selection.keyedRows(rows, providers).map(row => row.key); }
  Component.onCompleted: {
    const a = {getResults: () => [{id: "open", name: "A"}, {id: "close", name: "A"}]};
    const b = {getResults: () => [{id: "open", name: "B"}]};
    const own = provider => Results.collect(provider, "getResults");
    const rows = own(a).concat(own(b));
    const selected = rows[2];
    check("equal ids of two providers", Selection.sameIdentity(rows[0], selected), false);
    check("the same row after a refresh", Selection.sameIdentity(own(b)[0], selected), true);
    check("named and recorded providers agree", Selection.sameIdentity({id: "open", provider: b}, selected), true);
    check("a recorded provider is not a named one", selected.provider === undefined, true);
    check("a refresh keeps the selection", Selection.afterRefresh(own(a).concat(own(b)), selected, 2, false), 2);
    check("a new order keeps the selection", Selection.afterRefresh(own(b).concat(own(a)), selected, 2, false), 0);
    check("a removed row is not replaced by its namesake", Selection.afterRefresh(own(a), selected, 2, false), 1);

    const before = keys(rows, [a, b]);
    const after = keys(own(b).concat(own(a)), [a, b]);
    check("every row has its own key", new Set(before).size, 3);
    check("keys follow the row", after, [before[2], before[0], before[1]]);
    const odd = [{id: 1}, {id: "1"}, {id: "1"}, {id: "1\u001f0"}, {id: "\",\"0"}, {name: "1"}, {}, null, {}];
    check("odd ids keep apart", new Set(keys(odd, [])).size, odd.length);
    check("a producer of nothing", Selection.producer({id: 1}), null);
    finish();
  }
'''

# One provider of the core test; both use the same id for their row.
PROVIDER = r'''
  QtObject {
    id: %(id)s
    property int score: %(score)d
    property bool handleSearch: true
    property string supportedLayouts: "list"
    function getResults() {
      return [{id: "open", name: "%(name)s", _score: score, isImage: false, onActivate: () => root.activated.push("%(name)s")}];
    }
  }
'''

# The real launcher core with these two providers.
CORE = r'''import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Launcher

ShellRoot {
  id: root
''' + REPORT + PROVIDER % dict(id="first", name="A", score=2) + PROVIDER % dict(id="second", name="B", score=1) + r'''
  property var activated: []
  LauncherCore { id: core; width: 500; height: 500 }
  function state() { return [core.selectedIndex, core.selection.item ? core.selection.item.name : null]; }
  Component.onCompleted: Qt.callLater(() => {
    core.providers = [first, second];
    core.isOpen = true;
    core.openReady = true;
    core.searchText = "open";
    check("both rows are shown", [core.results.map(item => item.name), new Set(core.shownKeys).size], [["A", "B"], 2]);
    core.selectNext();
    core.updateResults();
    check("a refresh keeps the selected row", state(), [1, "B"]);
    core.activate();
    second.score = 3;
    core.updateResults();
    check("a new order keeps the selected row", state(), [0, "B"]);
    core.activate();
    check("activation runs the selected row's action", activated, ["B", "B"]);
    core.isOpen = false;
    finish();
  })
}
'''


class LauncherResultOwnerTest(TreeTest):
    def test_rules(self):
        tree = self.tree()
        tree.product("Modules/Panels/Launcher/Helpers")
        tree.shell(IMPORTS, UNITS)
        self.assertShellPasses(tree)

    def test_core_keeps_the_selected_provider(self):
        tree = self.tree()
        tree.product_shell()
        tree.write("shell.qml", bootstrap_fixture(CORE))
        self.assertShellPasses(tree, seconds=60, session=True)


if __name__ == "__main__":
    main()
