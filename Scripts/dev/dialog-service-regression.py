#!/usr/bin/env python3
"""Guest-only: every dialog request is answered, and survey fields arrive intact."""
import os
import subprocess

from qml_tree import TreeTest, main

IMPORTS = "import qs.Commons\nimport qs.Services.UI"

NO_PANEL = r'''
  readonly property var kinds: ["alert", "confirm", "prompt", "survey"]
  Component.onCompleted: {
    const path = kind => Quickshell.env("TREE") + "/" + kind;
    DialogService.alert("Question", path("alert"));
    DialogService.confirm("Question", path("confirm"));
    DialogService.prompt("Question", path("prompt"), "default");
    DialogService.survey("Question", Qt.btoa("[]"), path("survey"));
    check("each failure is logged", Receipt.warnings.length, 4);
    waiting.running = true;
  }
  // Ends when all four callers have read their reply.
  Process {
    id: waiting
    command: ["sh", "-c", "cd \"$TREE\"; for kind in alert confirm prompt survey; do while [ ! -e $kind.read ]; do sleep .05; done; done"]
    onExited: finish()
  }
'''


class DialogServiceTest(TreeTest):
    def service(self):
        tree = self.tree()
        tree.product("Services/UI/DialogService.qml", "Helpers")
        tree.singleton("Commons/Receipt.qml", "property var warnings: []\nproperty var shown: []")
        tree.singleton("Commons/Logger.qml", "function w(...words) { Receipt.warnings.push(words.join(' ')); }")
        return tree

    def test_missing_panel_sends_an_empty_reply(self):
        tree = self.service()
        tree.singleton("Services/UI/PanelService.qml", "function getPanel() { return null; }")
        readers = {}
        for kind in ("alert", "confirm", "prompt", "survey"):
            os.mkfifo(tree.root / kind)
            # The same bounded reader the command-line dialogs use.
            readers[kind] = subprocess.Popen(
                ["sh", "-c", 'timeout 15 cat "$1"; status=$?; touch "$1.read"; exit $status', "reader", tree.root / kind],
                stdout=subprocess.PIPE)
        tree.shell(IMPORTS, NO_PANEL)
        try:
            self.assertShellPasses(tree)
        finally:
            replies = {kind: (reader.communicate(timeout=20)[0], reader.returncode) for kind, reader in readers.items()}
        self.assertEqual(replies, dict.fromkeys(readers, (b"", 0)))


if __name__ == "__main__":
    main()
