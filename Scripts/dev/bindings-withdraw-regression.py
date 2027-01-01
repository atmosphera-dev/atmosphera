#!/usr/bin/env python3
"""A caller takes back its keyboard shortcut request, with others before and behind it (VM only)."""
import deploy_probe
from qml_tree import TreeTest

SCENARIOS = ('waiting', 'stopped', 'behindForeign', 'running', 'runningFails', 'preparing', 'inCallback', 'ended',
             'unsaved', 'unsavedTwice', 'unsavedSetup', 'startFailed', 'startFails', 'bothFail', 'stored', 'storedTwice', 'storedOverForeign', 'storedThenFailed', 'storedThenApplied', 'keptWhileStoring',
             'keptWhileStoringFails')
RULES = r'''
  Component.onCompleted: {
    const bar = [["bar", "position"]], dock = [["dock"]];
    check("a whole section covers its settings, in either order", [Captures.overlap([["bar"]], bar), Captures.overlap(bar, [["bar"]])], [true, true]);
    check("other settings have nothing in common", [Captures.overlap(bar, dock), Captures.overlap(bar, [["bar", "density"]]), Captures.overlap([], bar)], [false, false, false]);
    check("one of several is enough", Captures.overlap(dock.concat(bar), bar), true);
    check("what is not saved yet", ["capturing", "retained", "saving", "stopped", "succeeded", "released", ""].filter(Captures.unresolved), ["capturing", "retained", "saving", "stopped"]);
    check("what saves edits", ["autosave", "save", "saveSelected", "flush", "retryGroup", "saveGroup", "reload", ""].filter(Captures.savesEdits), ["autosave", "save", "saveSelected", "flush"]);
    finish();
  }
'''


class RulesTest(TreeTest):
    def runTest(self):
        tree = self.tree()
        tree.product('Helpers')
        tree.shell('import "Helpers/ManagedCaptures.js" as Captures', RULES)
        self.assertShellPasses(tree)


if __name__ == '__main__':
    raise SystemExit(deploy_probe.main(__doc__, 'BINDINGS_WITHDRAW', 'bindings-withdraw.qml', SCENARIOS, RulesTest, 'none'))
