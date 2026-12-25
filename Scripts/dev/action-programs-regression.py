#!/usr/bin/env python3
"""Guest-only: actions that need a program are offered only while it is installed."""
from qml_probe import bootstrap_fixture
from qml_tree import REPORT, TreeTest, main

FIXTURE = r'''import QtQuick
import Quickshell
import Quickshell.Io
import "Services/Actions/ActionCommand.js" as ActionCommand
import qs.Commons
import qs.Services.Actions
import qs.Services.System

ShellRoot {
  id: root
''' + REPORT + r'''
  readonly property string command: "atmosphera ipc nightLight toggle"
  // What the stand-in for "command -v wlsunset" sees at each round of checks.
  readonly property var rounds: [["missing", "rm -f"], ["installed", "touch"], ["removed", "rm -f"]]
  property int round: -1
  // The checks of this round are under way. Those of the shell's start end without a verdict.
  property bool asked: false
  function neighbors() {
    const keys = ActionRegistry.actions.map(action => action.key);
    const start = keys.indexOf("core/dark-mode");
    return keys.slice(start, start + 2);
  }
  function next() {
    if (++round === rounds.length) {
      check("every program is looked for", Object.values(ActionCommand.PROGRAMS).filter(name => ProgramCheckerService[name] === undefined), []);
      return finish();
    }
    change.command = ["sh", "-c", rounds[round][1] + ' "$TREE/wlsunset"'];
    change.running = true;
  }
  Process {
    id: change
    onExited: {
      root.asked = true;
      ProgramCheckerService.checkAllPrograms();
    }
  }
  Connections {
    target: ProgramCheckerService
    function onChecksCompleted() {
      if (!root.asked)
        return;
      root.asked = false;
      const there = root.rounds[root.round][0] === "installed";
      check(root.rounds[root.round][0], [neighbors()[1], ActionRegistry.match(root.command) !== null],
            [there ? "core/night-light" : "core/desktop-widgets", there]);
      Qt.callLater(root.next);
    }
  }
  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      if (!ActionRegistry.ready)
        return;
      stop();
      root.next();
    }
  }
}
'''


class ActionProgramsTest(TreeTest):
    def test_night_light_needs_wlsunset(self):
        tree = self.tree()
        tree.product_shell()
        tree.program("sh", 'case "$*" in *"command -v wlsunset"*) [ -e "$TREE/wlsunset" ]; exit;; esac\nexec /bin/sh "$@"')
        tree.write("shell.qml", bootstrap_fixture(FIXTURE))
        self.assertShellPasses(tree, seconds=60, session=True)


if __name__ == "__main__":
    main()
