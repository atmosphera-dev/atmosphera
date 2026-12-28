#!/usr/bin/env python3
"""Guest-only: every dialog request is answered on its own, and survey fields arrive intact."""
import base64
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import time

from qml_probe import bootstrap_fixture
from qml_tree import REPORT, TreeTest, main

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
    check("a missing default is empty", read('[{"label":"a"},{"label":"b","default":null},{"label":"c","default":"d"}]'),
          [{label: "a", default: ""}, {label: "b", default: ""}, {label: "c", default: "d"}]);
    for (const value of ["", "text", "{", "{}", "null", "[null]", "[[]]", '[{"default":"a"}]', '[{"label":1,"default":""}]', '[{"label":"a","default":1}]', undefined, null, 4])
      check("not fields: " + JSON.stringify(value), read(value), null);
    check("reply in field order", DialogFields.reply([{label: "a"}, {label: "same"}, {label: "same"}, {label: ""}], ["1", "x y", "", "z"]),
          "a 1 same x y same -  z");
    check("reply without fields", DialogFields.reply([], []), "");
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
    command: ["sh", "-c", "while [ ! -e \"$TREE/reply.read\" ]; do sleep .05; done"]
    onExited: finish()
  }
'''

# The real panel in a plain window: layer surfaces need a compositor.
PANEL = r'''
  function collect(item, test, found) {
    if (test(item))
      found.push(item);
    for (const child of item.children || [])
      collect(child, test, found);
    return found;
  }
  function survey(fields, name) { dialog.showFor(3, "Title", JSON.stringify(fields), Quickshell.env("TREE") + "/" + name); }
  // The prompt's input comes first in the card, then one per survey field.
  function inputs() { return collect(dialog.contentItem, item => item.inputItem !== undefined, []).slice(1); }
  function submit() { collect(dialog.contentItem, item => item.text === "OK", [])[0].clicked(); }
  DialogPanel { id: dialog }
  Component.onCompleted: Qt.callLater(run)
  function run() {
    survey([{label: "", default: "none"}, {label: "same", default: "one"}, {label: "same", default: "two"}], "first");
    check("defaults", inputs().map(input => input.text), ["none", "one", "two"]);
    inputs()[1].text = "edited one";
    inputs()[2].text = "edited two";
    submit();
    survey([{label: "old", default: "old"}, {label: "old", default: "old"}], "unused");
    // Replacing an open survey destroys its inputs, some only later.
    survey([{label: "new", default: "a"}, {label: "new", default: ""}], "second");
    Qt.callLater(afterReplacement);
  }
  function afterReplacement() {
    check("a replacing survey has its own inputs", inputs().map(input => input.text), ["a", ""]);
    inputs()[0].text = "changed";
    submit();
    dialog.showFor(2, "Prompt", "typed default", Quickshell.env("TREE") + "/prompt");
    submit();
    replies.running = true;
  }
  Process {
    id: replies
    command: ["sh", "-c", "cd \"$TREE\"; for name in first second prompt; do while [ ! -s $name ]; do sleep .05; done; cat $name; echo; done"]
    stdout: StdioCollector { id: text }
    onExited: {
      check("each field keeps its own value", text.text.split("\n"), [" none same edited one same edited two", "new changed new -", "typed default", ""]);
      finish();
    }
  }
'''

# Real controls and real keys. A step is [name, keys, reply]; the dialog opens before it.
KEYBOARD = r'''import QtQuick
import QtTest
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Dialog

ShellRoot {
  id: root
''' + REPORT + r'''
  readonly property var steps: [
    ["Return confirms", confirm, [Qt.Key_Return], "true"],
    ["Tab reaches Cancel, and Return presses it", confirm, [Qt.Key_Tab, Qt.Key_Return], ""],
    ["the next dialog starts without that focus", confirm, [Qt.Key_Return], "true"],
    ["OK comes after Cancel", confirm, [Qt.Key_Tab, Qt.Key_Tab, Qt.Key_Return], "true"],
    ["Shift+Tab goes back to Cancel", confirm, [Qt.Key_Backtab, Qt.Key_Backtab, Qt.Key_Return], ""],
    ["Space presses the focused button", confirm, [Qt.Key_Tab, Qt.Key_Space], ""],
    ["Enter presses the focused button", confirm, [Qt.Key_Tab, Qt.Key_Tab, Qt.Key_Enter], "true"],
    ["Escape cancels, whatever has the focus", confirm, [Qt.Key_Tab, Qt.Key_Tab, Qt.Key_Escape], ""],
    ["a dialog that replaces another one starts without its focus", replaced, [Qt.Key_Return], "true"],
    ["Return in the text field sends the text", prompt, [Qt.Key_Return], "typed"],
    ["Cancel is next after the text field", prompt, [Qt.Key_Tab, Qt.Key_Return], ""],
    ["and then OK", prompt, [Qt.Key_Tab, Qt.Key_Tab, Qt.Key_Return], "typed"],
    ["Return confirms an alert", alert, [Qt.Key_Return], ""]
  ]
  property int step: 0
  property bool waiting: true
  function confirm(path) { dialog.showFor(1, "Question", "", path); }
  function prompt(path) { dialog.showFor(2, "Question", "typed", path); }
  function alert(path) { dialog.showFor(0, "Question", "", path); }
  function replaced(path) {
    confirm(Quickshell.env("TREE") + "/unused");
    find("Cancel").forceActiveFocus();
    confirm(path);
  }
  function survey(path) { dialog.showFor(3, "Question", JSON.stringify([{label: "a", default: "1"}, {label: "b", default: "2"}]), path); }
  function collect(item, test, found) {
    if (test(item))
      found.push(item);
    for (const child of item.children || [])
      collect(child, test, found);
    return found;
  }
  function find(text) { return collect(dialog.contentItem, item => item.text === text && item.outlined !== undefined, [])[0]; }
  function inputs() { return collect(dialog.contentItem, item => item.inputItem !== undefined && item.visible, []); }
  // What a user would call the thing with the focus.
  function focused() {
    const field = inputs().findIndex(input => input.inputItem.activeFocus);
    if (field >= 0)
      return "field " + (field + 1);
    return ["Cancel", "OK"].find(text => find(text).activeFocus) ?? "";
  }
  function open(show) {
    waiting = true;
    show(Quickshell.env("TREE") + "/step-" + step);
  }
  function units() {
    const button = (name, active) => ({name: name, activeFocus: active});
    const pressed = (first, second) => dialog.returnButton([button("first", first), button("second", second)], button("OK", false)).name;
    check("the button Return presses", [pressed(false, false), pressed(true, false), pressed(false, true)], ["OK", "first", "second"]);
  }
  DialogPanel { id: dialog }
  TestEvent { id: input }
  Component.onCompleted: Qt.callLater(() => open(steps[0][1]))
  // Keys go in once the dialog has the keyboard and a text field, if any, has the focus.
  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      if (!root.waiting || !dialog.visible || !dialog.contentItem.Window.active || (dialog.dialogType > 1 && root.focused() !== "field 1"))
        return;
      root.waiting = false;
      if (root.step === root.steps.length)
        return root.tour();
      for (const key of root.steps[root.step][2])
        input.keyClick(key, Qt.NoModifier, 0);
      reader.running = true;
    }
  }
  Process {
    id: reader
    command: ["sh", "-c", "until [ -e \"$TREE/step-$1\" ]; do sleep .05; done; cat \"$TREE/step-$1\"", "sh", String(root.step)]
    stdout: StdioCollector { id: reply }
    onExited: {
      const [name, , , expected] = root.steps[root.step];
      check(name, reply.text, expected);
      root.step++;
      root.open(root.step < root.steps.length ? root.steps[root.step][1] : root.survey);
    }
  }
  // Tab once around a survey, then the look of the focused buttons.
  function tour() {
    const order = [focused()];
    for (let i = 0; i < 12 && focused() !== "OK"; i++) {
      input.keyClick(Qt.Key_Tab, Qt.NoModifier, 0);
      if (focused() && focused() !== order[order.length - 1])
        order.push(focused());
    }
    check("reading order", order, ["field 1", "field 2", "Cancel", "OK"]);
    const border = text => collect(find(text), item => item.border !== undefined, [])[0].border.width;
    check("the focused button shows it", [border("OK") === Style.borderM, border("Cancel") === Style.borderS], [true, true]);
    check("in a color that stands out", [String(find("OK").focusBorderColor) !== String(find("OK").backgroundColor), String(find("Cancel").focusBorderColor) !== String(AtmoColor.mSurface)], [true, true]);
    units();
    finish();
  }
}
'''

# Three replies to pipes without a reader. The last one is read once all three are waiting.
ABANDONED = r'''
  function collect(item, test, found) {
    if (test(item))
      found.push(item);
    for (const child of item.children || [])
      collect(child, test, found);
    return found;
  }
  DialogPanel { id: dialog }
  Component.onCompleted: Qt.callLater(() => {
    const path = name => Quickshell.env("TREE") + "/" + name;
    DialogService.alert("Question", path("unopened"));
    for (const [name, text] of [["answered", "nobody reads this"], ["late", "read late"]]) {
      dialog.showFor(2, "Prompt", text, path(name));
      collect(dialog.contentItem, item => item.text === "OK", [])[0].clicked();
    }
    reader.running = true;
  })
  Process {
    id: reader
    command: ["/bin/sh", "-c", "cd \"$TREE\"; until [ \"$(grep -c dialog-reply started)\" = 3 ]; do sleep .05; done; cat late"]
    stdout: StdioCollector { id: text }
    onExited: {
      check("a reader that starts late gets the reply", text.text, "read late");
      finish();
    }
  }
'''

# More text than a pipe holds, for a reader that opens the pipe and then takes its time.
SLOW = r'''
  readonly property string reply: "x".repeat(100000)
  Component.onCompleted: {
    DialogService.sendReply(Quickshell.env("TREE") + "/slow", reply);
    reader.running = true;
  }
  Process {
    id: reader
    // Longer than a reply waits for its reader.
    command: ["sh", "-c", "exec 3< \"$TREE/slow\"; sleep 7; cat <&3"]
    stdout: StdioCollector { id: text }
    onExited: {
      check("a reader that has started gets the whole reply", text.text.length, reply.length);
      finish();
    }
  }
'''

# Leaves its reply waiting for a reader.
LAST = r'''
  Component.onCompleted: {
    DialogService.sendReply(Quickshell.env("TREE") + "/last", "in time");
    finish();
  }
'''

# The real IPC service and dialog. Each request makes the call a script makes, and reads its reply.
DIRECT = r'''import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Dialog
import qs.Services.Control

ShellRoot {
  id: root
''' + REPORT + r'''
  property var requests: [
    ["a missing default is an empty field", [{label: "a"}, {label: "b", default: null}, {label: "c", default: "kept"}],
     ["", "", "kept"], "a typed b - c kept"],
    ["a row without a label is refused", [{label: "a"}, {default: "b"}], null, ""]
  ]
  property var shown: null
  function collect(item, test, found) {
    if (test(item))
      found.push(item);
    for (const child of item.children || [])
      collect(child, test, found);
    return found;
  }
  DialogPanel { id: dialog; screen: Quickshell.screens[0] }
  Component.onCompleted: Qt.callLater(() => { IPCService.init(null); next(); })
  function next() {
    if (requests.length === 0)
      return finish();
    shown = null;
    caller.command = ["sh", "-c", 'mkfifo "$TREE/reply"; cat "$TREE/reply" & timeout 10 qs ipc --pid "$1" call dialog survey Title "$2" "$TREE/reply" 2>&1 || { echo "exit $?"; kill $!; }; wait; rm "$TREE/reply"',
                      "script", String(Quickshell.processId), Qt.btoa(JSON.stringify(requests[0][1]))];
    caller.running = true;
  }
  // Answers a dialog once its fields are there, as a user would.
  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      const inputs = dialog.visible && !shown ? collect(dialog.contentItem, item => item.inputItem !== undefined, []).slice(1) : [];
      if (inputs.length === 0)
        return;
      shown = inputs.map(input => input.text);
      inputs[0].text = "typed";
      collect(dialog.contentItem, item => item.text === "OK", [])[0].clicked();
    }
  }
  Process {
    id: caller
    stdout: StdioCollector { id: reply }
    onExited: {
      const [name, , fields, answer] = requests.shift();
      check(name, [shown, reply.text], [fields, answer]);
      next();
    }
  }
}
'''

# One dialog at a time, and what its callers get. A reply that somebody gave is a file here.
REQUESTS = r'''
  function path(name) { return Quickshell.env("TREE") + "/" + name; }
  function open() { return dialog.visible ? dialog.dialogQuestion : ""; }
  DialogPanel { id: dialog }
  Component.onCompleted: Qt.callLater(run)
  function run() {
    dialog.showFor(1, "first", "", path("first"));
    dialog.showFor(1, "second", "", path("second"));
    DialogService.cancel(path("first"));
    check("a cancel for a replaced request", open(), "second");
    DialogService.cancel(path("second/"));
    DialogService.cancel("");
    check("a cancel for no known request", open(), "second");
    dialog.showFor(3, "malformed", "broken", path("malformed"));
    check("a refused request replaces nothing", open(), "second");
    DialogService.cancel(path("second"));
    check("a cancel for the open request", open(), "");
    dialog.showFor(1, "nobody waits", "", "");
    DialogService.cancel("");
    check("a cancel without a name", open(), "nobody waits");
    dialog.showFor(2, "same", "", path("same"));
    dialog.showFor(2, "same again", "", path("same"));
    check("a repeated request stays open", [open(), dialog.replyPath], ["same again", path("same")]);
    replies.running = true;
  }
  Process {
    id: replies
    command: ["sh", "-c", "cd \"$TREE\"; for name in first.read malformed.read second; do until [ -e $name ]; do sleep .05; done; done; wc -c < second; ls same 2>/dev/null"]
    stdout: StdioCollector { id: text }
    onExited: {
      check("the cancelled request has an empty reply, the open one none", text.text.trim(), "0");
      // Its reply must not arrive while the test cleans up.
      DialogService.cancel(path("same"));
      last.running = true;
    }
  }
  Process {
    id: last
    command: ["sh", "-c", "until [ -e \"$TREE/same\" ]; do sleep .05; done"]
    onExited: finish()
  }
'''

# Panels that go away: one with an open request, one that was answered, one that was cancelled.
GONE = r'''
  function path(name) { return Quickshell.env("TREE") + "/" + name; }
  function press(item, text) {
    if (item.text === text && item.clicked) {
      item.clicked();
      return true;
    }
    return Array.from(item.children || []).some(child => press(child, text));
  }
  Component { id: panel; DialogPanel {} }
  property var dialogs: []
  property var until: null
  property var next: null
  function when(condition, action) {
    until = condition;
    next = action;
  }
  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      if (!root.until || !root.until())
        return;
      const action = root.next;
      root.until = null;
      action();
    }
  }
  Component.onCompleted: {
    dialogs = ["open", "answered", "cancelled"].map(() => panel.createObject(root));
    when(() => dialogs.length === 3, ask);
  }
  function ask() {
    ["open", "answered", "cancelled"].forEach((name, index) => dialogs[index].showFor(1, name, "", path(name)));
    when(() => dialogs.every(dialog => dialog.visible), reply);
  }
  function reply() {
    check("a button answers", press(dialogs[1].contentItem, "OK"), true);
    DialogService.cancel(path("cancelled"));
    when(() => !dialogs[1].visible && !dialogs[2].visible, remove);
  }
  function remove() {
    check("the open request waits", Receipt.shown, [[path("answered"), "true"], [path("cancelled"), ""]]);
    let left = 3;
    for (const dialog of dialogs) {
      dialog.Component.destruction.connect(() => {
        if (--left === 0)
          Qt.callLater(gone);
      });
      dialog.destroy();
    }
  }
  function gone() {
    check("only the open request is answered then, as cancelled", Receipt.shown.slice(2), [[path("open"), "", "unanswered"]]);
    waiting.running = true;
  }
  // Ends when all callers have read their reply.
  Process {
    id: waiting
    command: ["sh", "-c", "cd \"$TREE\"; for name in open answered cancelled; do while [ ! -e $name.read ]; do sleep .05; done; done"]
    onExited: finish()
  }
'''

# A dialog that is refused, dialogs that go without an answer, and two that are cancelled and answered.
UNANSWERED = r'''
  function path(name) { return Quickshell.env("TREE") + "/" + name; }
  function press(item, text) {
    if (item.text === text && item.clicked) {
      item.clicked();
      return true;
    }
    return Array.from(item.children || []).some(child => press(child, text));
  }
  Component { id: panel; DialogPanel {} }
  DialogPanel { id: dialog }
  property var other: null
  Component.onCompleted: {
    other = panel.createObject(root);
    Qt.callLater(run);
  }
  function run() {
    dialog.showFor(3, "malformed", "broken", path("malformed"));
    for (const name of ["replaced", "missing", "pipe", "closed"])
      dialog.showFor(1, name, "", path(name));
    // What the compositor does to a window when its monitor goes.
    dialog.visible = false;
    dialog.showFor(1, "cancelled", "", path("cancelled"));
    DialogService.cancel(path("cancelled"));
    dialog.showFor(1, "answered", "", path("answered"));
    check("a button answers", press(dialog.contentItem, "OK"), true);
    other.showFor(1, "destroyed", "", path("destroyed"));
    other.Component.destruction.connect(() => Qt.callLater(gone));
    other.destroy();
  }
  function gone() {
    const names = ["malformed", "replaced", "missing", "pipe", "closed", "destroyed"];
    check("one line in the log for each dialog without an answer", Receipt.warnings.map(line => names.filter(name => line.endsWith(path(name)))), names.map(name => [name]));
    finish();
  }
'''

# Requests that open no dialog: there is no panel, or the survey is malformed.
UNOPENED = r'''
  Component.onCompleted: {
    const path = name => Quickshell.env("TREE") + "/" + name;
    DialogService.alert("Question", path("alert"));
    DialogService.confirm("Question", path("confirm"));
    DialogService.prompt("Question", path("prompt"), "default");
    DialogService.survey("Question", Qt.btoa("[]"), path("survey"));
    DialogService.survey("Question", "broken", path("malformed"));
    DialogService.confirm("Question", path("missing"));
    const names = ["alert", "confirm", "prompt", "survey", "malformed", "missing"];
    check("one line in the log for each", Receipt.warnings.map(line => names.filter(name => line.endsWith(path(name)))), names.map(name => [name]));
    finish();
  }
'''

# The real IPC service and dialog, and callers that use the shipped transport.
CALLERS = r'''import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Dialog
import qs.Services.Control

ShellRoot {
  id: root
''' + REPORT + r'''
  // Set to what happens once the dialog with that question is open.
  property var awaited: null
  function open() { return dialog.visible ? dialog.dialogQuestion : ""; }
  function collect(item, test, found) {
    if (test(item))
      found.push(item);
    for (const child of item.children || [])
      collect(child, test, found);
    return found;
  }
  function request(caller, next) {
    awaited = {question: caller.question, next: next};
    caller.running = true;
  }
  component Caller: Process {
    property string question
    property var ended
    property alias answer: output.text
    command: ["bash", "-c", 'set -euo pipefail; QS=qs; PID=$1; source "$TREE/Scripts/bash/dialog-reply.sh"; dialog_request confirm "$2"; if dialog_read; then echo "answered $result"; else echo "timed out"; fi',
              "caller", String(Quickshell.processId), question]
    stdout: StdioCollector { id: output }
    onExited: code => ended(code)
  }
  DialogPanel { id: dialog; screen: Quickshell.screens[0] }
  Component.onCompleted: Qt.callLater(() => {
    IPCService.init(null);
    request(first, () => request(second, () => {}));
  })
  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      if (!root.awaited || root.open() !== root.awaited.question)
        return;
      const next = root.awaited.next;
      root.awaited = null;
      next();
    }
  }
  // Its clean-up has run by the time a caller ends.
  Caller {
    id: first
    question: "first"
    ended: () => {
      check("the replaced caller is answered, and its clean-up leaves the new dialog open", [answer.trim(), root.open()], ["answered", "second"]);
      if (second.running)
        second.signal(15);
      else
        finish();
    }
  }
  Caller {
    id: second
    question: "second"
    ended: code => {
      check("a caller that is stopped closes its own dialog", [code, answer, root.open()], [143, "", ""]);
      root.request(third, () => root.collect(dialog.contentItem, item => item.text === "OK", [])[0].clicked());
    }
  }
  Caller {
    id: third
    question: "third"
    ended: code => {
      check("the next request is answered as usual", [code, answer.trim(), root.open()], [0, "answered true", ""]);
      finish();
    }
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
        tree.product("Services/UI/DialogService.qml", "Helpers", "Scripts/python/src/dialog")
        tree.singleton("Commons/Receipt.qml", "property var warnings: []\nproperty var shown: []")
        tree.singleton("Commons/Logger.qml", "function w(...words) { Receipt.warnings.push(words.join(' ')); }")
        return tree

    @contextlib.contextmanager
    def waiting_callers(self, tree, *names):
        """Callers that wait for a reply. What each read, and its exit code, is known at the end."""
        readers, replies = {}, {}
        for name in names:
            os.mkfifo(tree.root / name)
            # The same bounded reader the command-line dialogs use.
            readers[name] = subprocess.Popen(
                ["sh", "-c", 'timeout 15 cat "$1"; status=$?; touch "$1.read"; exit $status', "reader", tree.root / name],
                stdout=subprocess.PIPE)
        try:
            yield replies
        finally:
            for name, reader in readers.items():
                replies[name] = (reader.communicate(timeout=20)[0], reader.returncode)

    def test_missing_panel_sends_an_empty_reply(self):
        tree = self.service()
        tree.singleton("Services/UI/PanelService.qml", "function getPanel() { return null; }")
        tree.shell(IMPORTS, NO_PANEL)
        kinds = ("alert", "confirm", "prompt", "survey")
        with self.waiting_callers(tree, *kinds) as replies:
            self.assertShellPasses(tree)
        self.assertEqual(replies, dict.fromkeys(kinds, (b"", 0)))

    def test_field_rules(self):
        tree = self.tree()
        tree.product("Helpers/DialogFields.js")
        tree.shell('import "Helpers/DialogFields.js" as DialogFields', UNITS)
        self.assertShellPasses(tree)

    def test_direct_ipc_request(self):
        tree = self.tree()
        tree.product_shell()
        tree.write("shell.qml", bootstrap_fixture(DIRECT))
        self.assertShellPasses(tree, seconds=90, session=True)

    def test_callers_keep_to_their_own_dialog(self):
        tree = self.tree()
        tree.product_shell()
        tree.write("shell.qml", bootstrap_fixture(CALLERS))
        self.assertShellPasses(tree, seconds=90, session=True, ATMOSPHERA_DIALOG_TIMEOUT="20")

    def plain_window(self, tree):
        """A layer surface gets no keyboard here, and none at all without a compositor."""
        panel = tree.root / "Modules/Dialog/DialogPanel.qml"
        text = panel.read_text()
        lines = [line for line in text.splitlines() if "WlrLayershell." not in line]
        panel.write_text("\n".join(lines).replace("\nPanelWindow {", "\nFloatingWindow {") + "\n")

    def test_buttons_by_keyboard(self):
        tree = self.tree()
        tree.product_shell()
        self.plain_window(tree)
        tree.write("shell.qml", bootstrap_fixture(KEYBOARD))
        self.assertShellPasses(tree, seconds=60, session=True)

    def panel(self):
        """The real panel in a plain window, with stand-ins for its controls."""
        tree = self.service()
        tree.product("Modules/Dialog/DialogPanel.qml")
        self.plain_window(tree)
        tree.singleton("Services/UI/PanelService.qml", "function registerPanel() {} function getPanel() { return null; }")
        tree.singleton("Commons/AtmoColor.qml", "\n".join(
            f'readonly property color {name}: "white"' for name in ("mSurface", "mOutline", "mOnSurface", "mOnSurfaceVariant", "mOnPrimary")))
        tree.singleton("Commons/Style.qml", "\n".join(
            f"readonly property int {name}: 4" for name in ("radiusS", "borderS", "marginL", "marginM", "marginXS",
                                                           "fontSizeL", "fontSizeXS", "fontWeightMedium")))
        tree.write("Widgets/NTextInput.qml", "import QtQuick\nItem { property alias text: input.text; property Item inputItem: input; "
                   "signal accepted; implicitHeight: 20; TextInput { id: input } }")
        tree.write("Widgets/NButton.qml", "import QtQuick\nItem { property string text; property string icon; property bool outlined; "
                   "property bool keyboardAccessible; property color focusBorderColor; signal clicked }")
        tree.write("Widgets/NImageText.qml", "import QtQuick\nText { property string format; property real pointSize; property bool applyUiScale }")
        tree.write("Widgets/NScopedShortcut.qml", "import QtQuick\nQtObject { property var scope; property string sequence; signal activated }")
        return tree

    def test_fields_with_the_same_label_keep_their_own_values(self):
        tree = self.panel()
        tree.shell(IMPORTS + "\nimport qs.Modules.Dialog", PANEL)
        self.assertShellPasses(tree)

    def test_a_request_is_answered_and_cancelled_by_name(self):
        tree = self.panel()
        tree.shell(IMPORTS + "\nimport qs.Modules.Dialog", REQUESTS)
        with self.waiting_callers(tree, "first", "malformed") as replies:
            self.assertShellPasses(tree)
        self.assertEqual(replies, dict(first=(b"", 0), malformed=(b"", 0)))

    def test_a_reply_nobody_gave_changes_no_file(self):
        tree = self.panel()
        files = ("malformed", "replaced", "destroyed", "closed", "cancelled", "answered")
        for name in files:
            tree.write(name, "a file")
        tree.shell(IMPORTS + "\nimport qs.Modules.Dialog", UNANSWERED)
        self.addCleanup(self.stop_writers, tree)
        with self.waiting_callers(tree, "pipe") as replies, self.subTest("the shell's own checks"):
            self.assertShellPasses(tree)
        self.assertEqual(replies, dict(pipe=(b"", 0)))
        self.wait_for_writers(tree, "a reply is still on its way")
        self.assertEqual({name: (tree.root / name).read_text() for name in files},
                         dict(malformed="a file", replaced="a file", destroyed="a file", closed="a file", cancelled="", answered="true"))
        self.assertFalse((tree.root / "missing").exists(), "a reply nobody gave created a file")

    def test_a_request_that_never_opened_changes_no_file(self):
        tree = self.service()
        tree.singleton("Services/UI/PanelService.qml", "function getPanel() { return null; }")
        files = ("alert", "confirm", "prompt", "survey", "malformed")
        for name in files:
            tree.write(name, "a file")
        tree.shell(IMPORTS, UNOPENED)
        self.addCleanup(self.stop_writers, tree)
        with self.subTest("the shell's own checks"):
            self.assertShellPasses(tree)
        self.wait_for_writers(tree, "a reply is still on its way")
        self.assertEqual({name: (tree.root / name).read_text() for name in files}, dict.fromkeys(files, "a file"))
        self.assertFalse((tree.root / "missing").exists(), "a reply nobody gave created a file")

    def test_a_request_is_answered_when_its_panel_goes(self):
        tree = self.panel()
        # Note each reply as it is sent; the shipped program still sends it.
        service = tree.root / "Services/UI/DialogService.qml"
        for head, reply in (("function sendReply(replyPath: string, text: string) {", "[replyPath, text]"),
                            ("function replyEmpty(replyPath: string, reason: string) {", '[replyPath, "", "unanswered"]')):
            self.assertEqual(service.read_text().count(head), 1)
            service.write_text(service.read_text().replace(head, f"{head}\n    Receipt.shown.push({reply});"))
        tree.shell(IMPORTS + "\nimport qs.Modules.Dialog", GONE)
        with self.waiting_callers(tree, "open", "answered", "cancelled") as replies:
            self.assertShellPasses(tree)
        self.assertEqual(replies, dict(open=(b"", 0), answered=(b"true", 0), cancelled=(b"", 0)))

    def writers(self, tree):
        """Processes that still hold a reply for one of this tree's pipes."""
        found = []
        for path in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                command = path.read_bytes()
            except OSError:
                continue
            if b"dialog-reply" in command and os.fsencode(tree.root) in command:
                found.append(int(path.parent.name))
        return found

    def wait_for_writers(self, tree, problem):
        deadline = time.monotonic() + 30
        while self.writers(tree) and time.monotonic() < deadline:
            time.sleep(.1)
        self.assertEqual(self.writers(tree), [], problem)

    def stop_writers(self, tree):
        for process in self.writers(tree):
            try:
                os.kill(process, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def test_a_reply_nobody_reads_does_not_wait_forever(self):
        tree = self.panel()
        for name in ("unopened", "answered", "late"):
            os.mkfifo(tree.root / name)
        # Shows that each writer started before its end is awaited.
        for program in ("sh", "python3"):
            tree.program(program, f'echo "$*" >> "$TREE/started"\nexec /usr/bin/{program} "$@"')
        tree.shell(IMPORTS + "\nimport qs.Modules.Dialog", ABANDONED)
        self.addCleanup(self.stop_writers, tree)
        self.assertShellPasses(tree)
        self.wait_for_writers(tree, "a reply still waits for a reader")

    def test_a_slow_reader_gets_the_whole_reply(self):
        tree = self.service()
        tree.singleton("Services/UI/PanelService.qml", "function getPanel() { return null; }")
        os.mkfifo(tree.root / "slow")
        self.addCleanup(self.stop_writers, tree)
        tree.shell(IMPORTS, SLOW)
        self.assertShellPasses(tree, seconds=30)

    def test_a_reader_at_the_last_moment_gets_the_whole_reply(self):
        """The writer is held while its time runs out and a reader arrives."""
        tree = self.service()
        tree.singleton("Services/UI/PanelService.qml", "function getPanel() { return null; }")
        os.mkfifo(tree.root / "last")
        self.addCleanup(self.stop_writers, tree)
        tree.shell(IMPORTS, LAST)
        self.assertShellPasses(tree)
        # Long enough to be waiting for a reader, well before the limit.
        time.sleep(2)
        waiting = self.writers(tree)
        self.assertTrue(waiting, "the reply does not wait for a reader")
        # The oldest one opens the pipe; a helper process may only keep the time.
        writer = min(waiting)
        os.kill(writer, signal.SIGSTOP)
        reader = subprocess.Popen(["cat", tree.root / "last"], stdout=subprocess.PIPE)
        self.addCleanup(reader.kill)
        time.sleep(6)
        os.kill(writer, signal.SIGCONT)
        try:
            reply = reader.communicate(timeout=20)[0]
        except subprocess.TimeoutExpired:
            self.fail("the reader still waits for a reply that will never come")
        self.assertEqual(reply, b"in time")

    def test_reply_program(self):
        path = self.source / "Scripts/python/src/dialog/dialog-reply.py"
        spec = importlib.util.spec_from_file_location("dialog_reply", path)
        program = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(program)
        with tempfile.TemporaryDirectory() as directory:
            pipe = os.path.join(directory, "pipe")
            os.mkfifo(pipe)
            self.assertFalse(program.send_reply("text", pipe, 0), "nobody reads")
            reader = os.open(pipe, os.O_RDONLY | os.O_NONBLOCK)
            self.assertTrue(program.send_reply("late \u00e9", pipe, 0), "a reader without any time left")
            self.assertEqual(os.read(reader, 100).decode(), "late \u00e9")
            descriptor = program.open_for_reader(pipe, 0)
            self.assertTrue(os.get_blocking(descriptor), "a long reply waits for its reader")
            os.close(reader)
            os.close(descriptor)
            plain = os.path.join(directory, "plain")
            Path(plain).write_text("an older, longer reply")
            self.assertTrue(program.send_reply("new", plain, 0))
            self.assertEqual(Path(plain).read_text(), "new")
            with self.assertRaises(OSError):
                program.send_reply("text", os.path.join(directory, "missing", "pipe"), 0)

            # A reply nobody gave, to anything a path can lead to.
            link, missing, bound = (os.path.join(directory, name) for name in ("link", "missing", "socket"))
            os.symlink(plain, link)
            with socket.socket(socket.AF_UNIX) as server:
                server.bind(bound)
                for target in (plain, link, missing, os.path.join(missing, "pipe"), directory, os.devnull, bound):
                    self.assertIsNone(program.open_pipe(target), target)
                    self.assertFalse(program.send_reply("", target, 0, pipe_only=True), target)
            self.assertEqual(Path(plain).read_text(), "new")
            self.assertFalse(os.path.exists(missing))
            self.assertFalse(program.send_reply("", pipe, 0, pipe_only=True), "nobody reads")
            reader = os.open(pipe, os.O_RDONLY | os.O_NONBLOCK)
            self.addCleanup(os.close, reader)
            self.assertTrue(program.send_reply("whole", pipe, 0, pipe_only=True))
            self.assertEqual(os.read(reader, 100), b"whole")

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
        with self.waiting_callers(tree, "reply") as replies:
            self.assertShellPasses(tree, FIELDS=payload, EXPECTED=json.dumps(FIELDS))
        self.assertEqual(replies, dict(reply=(b"", 0)), "a malformed survey is answered")


if __name__ == "__main__":
    main()
