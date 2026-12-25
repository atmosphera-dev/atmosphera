#!/usr/bin/env python3
"""Guest-only: every dialog request is answered, and survey fields arrive intact."""
import base64
import json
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

UNITS = r'''
  Component.onCompleted: {
    const read = value => DialogFields.read(value, Qt.atob);
    const fields = [{label: "", default: ""}, {label: "same", default: "a\n\t"}, {label: "same", default: "\u00e9"}];
    check("a list", read(fields), fields);
    check("plain JSON", read(JSON.stringify(fields)), fields);
    check("no fields", read("[]"), []);
    check("only the known texts are kept", read([{label: "a", default: "b", extra: 1}]), [{label: "a", default: "b"}]);
    for (const value of ["", "text", "{", "{}", "null", "[null]", "[[]]", '[{"label":"a"}]', '[{"label":1,"default":""}]', undefined, null, 4])
      check("not fields: " + JSON.stringify(value), read(value), null);
    finish();
  }
'''

SURVEY = r'''
  Component.onCompleted: {
    DialogService.survey("Title", Quickshell.env("FIELDS"), "/unused");
    check("the dialog gets the fields", Receipt.shown, [[3, "Title", JSON.parse(Quickshell.env("EXPECTED")), "/unused"]]);
    Receipt.shown = [];
    DialogService.survey("Title", "broken", Quickshell.env("TREE") + "/reply");
    check("a malformed survey opens nothing", Receipt.shown, []);
    waiting.running = true;
  }
  Process {
    id: waiting
    command: ["sh", "-c", "while [ ! -e \"$TREE/reply\" ]; do sleep .05; done; wc -c < \"$TREE/reply\""]
    stdout: StdioCollector { id: size }
    onExited: {
      check("a malformed survey is answered", size.text.trim(), "0");
      finish();
    }
  }
'''

# Runs the shipped command against a stand-in shell that reports what it received.
ARGUMENTS = ["plain", "value", "quote\"s 'n \\ $(id)", "tab\there", "lines\nand\r\n", "ends with newline\n", "empty", "-",
             "\u00e9\U0001f600", "- ", "plain", ""]
FIELDS = [dict(label=label, default="" if default == "-" else default)
          for label, default in zip(ARGUMENTS[::2], ARGUMENTS[1::2])]
QS = r'''
[ "$4" = call ] && [ "$6" = survey ] || exit 0
printf '%s' "$7" > "$TREE/title"; printf '%s' "$8" > "$TREE/fields"; printf 'the answer' > "$9"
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

    def test_field_rules(self):
        tree = self.tree()
        tree.product("Helpers/DialogFields.js")
        tree.shell('import "Helpers/DialogFields.js" as DialogFields', UNITS)
        self.assertShellPasses(tree)

    def survey_payload(self, tree, *title):
        tree.product("Scripts/bash", "Scripts/python/src/dialog")
        tree.program("qs", QS)
        tree.program("busctl", 'case "$*" in *GetNameOwner*) echo \'s ":1.7"\';; *ProcessID*) echo "u 4242";; *) echo "b true";; esac')
        environment = tree.environment()
        result = subprocess.run(["bash", tree.root / "Scripts/bash/atmosphera-survey", *title, *ARGUMENTS],
                                env=environment, capture_output=True, text=True, timeout=30)
        self.assertEqual((result.returncode, result.stdout), (0, "the answer\n"), result.stderr)
        self.assertEqual((tree.root / "title").read_text(), "".join(title))
        return (tree.root / "fields").read_text()

    def test_command_line_fields_reach_the_dialog_unchanged(self):
        for title in ((), ("Title",)):
            payload = self.survey_payload(self.tree(), *title)
            self.assertEqual(json.loads(base64.b64decode(payload, validate=True)), FIELDS)
        tree = self.service()
        tree.singleton("Services/UI/PanelService.qml", '''
          function getPanel() { return {showFor: (...call) => Receipt.shown.push(call)}; }''')
        tree.shell(IMPORTS, SURVEY)
        self.assertShellPasses(tree, FIELDS=payload, EXPECTED=json.dumps(FIELDS))


if __name__ == "__main__":
    main()
