import QtQuick
import Quickshell
import qs.Services.System

// The file changes while a rule is open in the editor, or as its row is used.
ShellRoot {
  id: root
  readonly property var alpha: ({
                                  pattern: "alpha",
                                  action: "block"
                                })
  readonly property var beta: ({
                                 pattern: "beta",
                                 action: "mute"
                               })
  readonly property var changedAlpha: ({
                                         pattern: "alpha",
                                         action: "mute"
                                       })

  function openAlpha() {
    page.editButton("alpha").clicked();
    probe.check(page.popup.opened, "the editor opens");
  }

  function deleteAlpha() {
    page.deleteButton("alpha").clicked();
    probe.check(page.inUse() === "beta", "the button removes its row's rule");
  }

  // Qt drops a click on a replaced row, so these pass on what the row showed.
  function deleteStaleRow() {
    const shown = page.row("alpha").modelData;
    NotificationRulesService.applyFile(page.fileText([beta, alpha]));
    NotificationRulesService.removeRule(shown);
    probe.check(page.inUse() === "beta", "deleting a row that moved removes its own rule: " + page.inUse());
  }

  function deleteGoneRow() {
    const shown = page.row("alpha").modelData;
    NotificationRulesService.applyFile(page.fileText([beta]));
    NotificationRulesService.removeRule(shown);
    probe.check(page.inUse() === "beta" && !NotificationRulesService.saving, "deleting a row whose rule is gone removes nothing: " + page.inUse());
  }

  function deleteCopies() {
    probe.check(page.inUse() === "alpha,beta", "identical rules are one: " + page.inUse());
    page.deleteButton("alpha").clicked();
    probe.check(page.inUse() === "beta", "deleting a rule deletes its copies: " + page.inUse());
  }

  function plan() {
    const steps = [];
    function step(name, ready, act) {
      steps.push([name, ready, act]);
    }
    // Emptied first, so that the next list is seen to load.
    const start = rules => {
      step("an empty list", () => page.settled && page.ready, () => page.replaceFile([]));
      step("the empty list in use", () => page.settled && page.inUse() === "", () => page.replaceFile(rules));
      step("the list in use", () => page.settled && page.inUse() === page.patterns(rules), () => {});
    };
    const editDuring = (change, expected, name) => {
      start([alpha, beta]);
      step("an open editor", () => true, () => {
        openAlpha();
        page.replaceFile(change);
      });
      step("the outside change", () => page.settled && JSON.stringify(NotificationRulesService.rules) === JSON.stringify(change), () => page.enter("edited"));
      step("the saved editor", () => page.settled && page.onDisk().includes("edited"), () => probe.check(page.onDisk() === expected && page.inUse() === expected, name + ": " + page.onDisk()));
    };
    editDuring([beta, alpha], "beta,edited", "a moved rule is edited where it is now");
    editDuring([beta], "beta,edited", "a removed rule comes back as a new one");
    editDuring([changedAlpha, beta], "alpha,beta,edited", "a changed rule is left alone");
    start([alpha, beta]);
    step("a row", () => true, deleteAlpha);
    step("the deleted row", () => page.settled, () => probe.check(page.onDisk() === "beta", "the file loses the deleted rule"));
    start([alpha, beta]);
    step("a stale row", () => true, deleteStaleRow);
    step("its removal", () => page.settled, () => probe.check(page.onDisk() === "beta", "the file loses that rule only"));
    start([alpha, beta]);
    step("a gone row", () => true, deleteGoneRow);
    step("a list with copies", () => page.settled, () => page.replaceFile([alpha, beta, alpha]));
    step("the copies loaded", () => page.settled && page.inUse().startsWith("alpha,beta"), deleteCopies);
    step("the deleted copies", () => page.settled, () => probe.check(page.onDisk() === "beta", "the file loses every copy: " + page.onDisk()));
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
