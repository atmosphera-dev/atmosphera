import QtQuick
import Quickshell
import qs.Services.System

ShellRoot {
  id: root

  function checkFirstSave() {
    probe.check(!NotificationRulesService.saveFailed && !page.message.visible, "a saved edit shows no error");
    page.replaceFile([
                       {
                         pattern: "outside",
                         action: "mute"
                       }
                     ]);
  }

  function checkOutsideChange() {
    probe.check(page.action("first") === null, "the outside change replaces the rules");
    page.sh('printf \'{"rules":[\' > "$1"');
  }

  function finishFile() {
    page.sh('printf %s "$2" > "$1"', page.fileText([
                                                     {
                                                       pattern: "finished",
                                                       action: "block"
                                                     }
                                                   ]));
  }

  function checkFailedSave() {
    probe.check(page.action("kept") === "block" && page.onDisk() === "finished", "the unsaved edit stays in use");
    probe.check(page.message.visible && page.retry.visible, "the failure is shown with a retry");
    page.retry.activate();
  }

  function checkFailedRetry() {
    probe.check(page.action("kept") === "block", "the edit survives a failed retry");
    page.sh('chmod 0600 "$1"');
  }

  function checkRetriedSave() {
    probe.check(page.onDisk() === "finished,kept" && !page.message.visible, "a retry saves every rule and clears the error");
    page.add("one");
    page.add("two");
  }

  function checkQuickSaves() {
    probe.check(page.inUse() === "finished,kept,one,two", "the later save holds both edits");
    page.sh('rm "$1"');
  }

  function plan() {
    const steps = [];
    function step(name, ready, act) {
      steps.push([name, ready, act]);
    }
    step("settings", () => page.ready, () => page.add("first"));
    step("the first save", () => page.settled && page.onDisk() === "first", checkFirstSave);
    step("an outside change reaches filtering", () => page.action("outside") === "mute", checkOutsideChange);
    step("an unfinished file", () => page.shellDone, finishFile);
    step("the finished file", () => page.action("finished") === "block", () => page.sh('chmod 0400 "$1"'));
    step("a file that cannot be written", () => page.shellDone, () => page.add("kept"));
    step("the failed save", () => page.failed, checkFailedSave);
    step("a second failure", () => page.failed, checkFailedRetry);
    step("a writable file", () => page.shellDone, () => page.retry.activate());
    step("the retried save", () => page.settled && !page.failed, checkRetriedSave);
    step("two quick saves", () => page.settled && page.onDisk() === "finished,kept,one,two", checkQuickSaves);
    step("a deleted file clears the rules", () => page.inUse() === "", () => {});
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
