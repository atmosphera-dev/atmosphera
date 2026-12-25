import QtQuick
import Quickshell
import qs.Services.System

// The file changes between a failed save and its retry.
ShellRoot {
  id: root
  readonly property string broken: '{"rules": [{"pattern": "typed by hand"},'

  function blocking(patterns) {
    return patterns.map(pattern => ({
      pattern: pattern,
      action: "block"
    }));
  }

    function editAlpha() {
    page.editButton("alpha").clicked();
    page.enter("edited");
  }

    function checkRetry() {
    probe.check(page.onDisk() === "outside,edited,beta", "the retry keeps the newer rules and the edit: " + page.onDisk());
    page.sh('printf %s "$2" > "$1"', broken);
  }

    function checkBroken() {
    probe.check(page.text() === broken, "a file that cannot be read is not overwritten");
    probe.check(page.action("later") === "block", "the edit stays in use");
    page.replaceFile(blocking(["repaired"]));
  }

    function checkBoth() {
    probe.check(page.onDisk() === "repaired,later", "both sides are saved: " + page.onDisk());
    page.sh('printf " \\n" > "$1"');
  }

    function checkBlank() {
    probe.check(page.failed && page.text() === " \n", "a blank file is not taken for an empty list");
    probe.check(page.inUse() === "repaired,later,again", "the rules and the edit stay in use: " + page.inUse());
    page.replaceFile(blocking(["restored"]));
  }

    function plan() {
    const steps = [];
    function step(name, ready, act) {
    steps.push([name, ready, act]);
  }
    step("settings", () => page.ready, () => page.replaceFile(blocking(["alpha", "beta"])));
    step("the rules", () => page.settled && page.inUse() === "alpha,beta", () => page.sh('chmod 0400 "$1"'));
    step("a file that cannot be written", () => page.shellDone, editAlpha);
    step("the failed save", () => page.failed, () => page.replaceFile(blocking(["outside", "alpha", "beta"])));
    step("a newer file", () => page.settled, () => page.retry.activate());
    step("the retried save", () => page.settled && !page.failed, checkRetry);
    step("a broken file", () => page.shellDone, () => page.add("later"));
    step("the refused save", () => page.settled, checkBroken);
    step("the repaired file", () => page.settled && page.action("repaired") === "block", () => page.retry.activate());
    step("both sides", () => page.settled && !page.failed, checkBoth);
    step("a blank file", () => page.shellDone, () => page.add("again"));
    step("the save onto a blank file", () => page.settled, checkBlank);
    step("the restored file", () => page.settled && page.action("restored") === "block", () => page.retry.activate());
    step("the last save", () => page.settled && !page.failed, () => probe.check(page.onDisk() === "restored,again", "the edit is saved after all: " + page.onDisk()));
    return steps;
  }

    RulesPage {
    id: page
    probe: probe
  }

    NotificationProbe {
    id: probe
    useProducer: false
    steps: root.plan()
  }
  }
