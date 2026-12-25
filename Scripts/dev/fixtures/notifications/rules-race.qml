import QtQuick
import Quickshell
import qs.Services.System

// Another program writes the file at a chosen moment of a save.
ShellRoot {
  id: root
  property int writes: 0
  property string committed: ""
  readonly property var overlapping: blocking(["alpha", "beta"]).concat([
                                                                          {
                                                                            pattern: "alph",
                                                                            action: "mute"
                                                                          }
                                                                        ])

  function blocking(patterns) {
    return patterns.map(pattern => ({
      pattern: pattern,
      action: "block"
    }));
  }

    function addDuringChange() {
    page.add("mine");
    page.beforeWrite(() => {
    if (++root.writes === 1)
    page.writeNow(blocking(["outside", "alpha"]));
  });
  }

    function addDuringChanges() {
    root.writes = 0;
    page.add("late");
    page.beforeWrite(() => page.writeNow(blocking(["change " + (++root.writes)])));
  }

    function checkGivenUp() {
    probe.check(page.failed && root.writes === 3, "a file that keeps changing fails the save: " + root.writes);
    probe.check(page.onDisk() === "change 3" && page.inUse() === "change 3,late", "both sides are kept: " + page.inUse());
    page.retry.activate();
  }

    function loseConfirmation(written, name) {
    page.afterWrite(bytes => {
    const rules = JSON.parse(bytes).rules;
    probe.check(page.patterns(rules) === written, name + " is written: " + page.patterns(rules));
    page.writeNow(rules.concat(blocking(["outside"])));
  });
  }

    function checkUnconfirmed(expected, name) {
    probe.check(page.failed && page.inUse() === expected, name + " is applied once: " + page.inUse());
    page.retry.activate();
  }

    // Two edits in one save, the second into what the first one replaced. Applied
    // again to their own result they would move the block rule behind the mute rule.
    function editBatch() {
    page.editButton("alpha").clicked();
    page.enter("gamma");
    page.editButton("beta").clicked();
    page.enter("alpha");
    page.afterWrite(bytes => {
    root.committed = bytes;
    page.writeNow(blocking(["passing"]));
  });
  }

    // Called while the save reports the failure, before the file is read again.
    function restoreOnFailure() {
    if (NotificationRulesService.saveFailed) {
    NotificationRulesService.saveFailedChanged.disconnect(root.restoreOnFailure);
    page.writeText(root.committed);
  }
  }

    function checkCommitted(name) {
    probe.check(page.inUse() === "gamma,alpha,alph" && page.action("alpha") === "block", name + " keeps the order: " + page.inUse());
    probe.check(!page.failed && page.text() === root.committed, name + " leaves the committed file: " + page.onDisk());
  }

    // The answer of a read that began before a save.
    function answerLate() {
    NotificationRulesService.reloadFile();
    const read = NotificationRulesService._reading;
    page.add("newest");
    NotificationRulesService.finishRead(read, page.fileText([]), "");
    probe.check(page.inUse() === "beta,outside,newest", "a late read changes nothing: " + page.inUse());
  }

    function plan() {
    const steps = [];
    function step(name, ready, act) {
    steps.push([name, ready, act]);
  }
    function start(rules, shown) {
    step("an empty list", () => page.settled && page.ready, () => page.replaceFile([]));
    step("the empty list in use", () => page.settled && page.inUse() === "", () => page.replaceFile(rules));
    step("the list in use", () => page.settled && page.inUse().startsWith(shown), () => {});
  }
    function lose(act, written, after, name) {
    step(name, () => true, () => {
    act();
    loseConfirmation(written, name);
  });
    step(name + " without confirmation", () => page.settled, () => checkUnconfirmed(after, name));
    step(name + " again", () => page.settled, () => probe.check(!page.failed && page.onDisk() === after, name + " is saved once: " + page.onDisk()));
  }
    start(blocking(["alpha"]), "alpha");
    step("a change before the write", () => true, addDuringChange);
    step("the merged save", () => page.settled, () => probe.check(!page.failed && page.onDisk() === "outside,alpha,mine", "the save starts over: " + page.onDisk()));
    start(blocking(["alpha"]), "alpha");
    step("endless changes", () => true, addDuringChanges);
    step("the abandoned save", () => page.settled, checkGivenUp);
    step("the quiet retry", () => page.settled, () => probe.check(!page.failed && page.onDisk() === "change 3,late", "the retry saves both: " + page.onDisk()));
    start(blocking(["alpha", "alpha", "beta"]), "alpha");
    lose(() => page.deleteButton("alpha").clicked(), "beta", "beta,outside", "a deletion");
    start(blocking(["alpha", "beta"]), "alpha,beta");
    lose(() => {
    page.editButton("alpha").clicked();
    page.enter("beta");
  }, "beta", "beta,outside", "a change into an equal rule");
    step("a late read", () => page.settled, answerLate);
    step("its save", () => page.settled, () => probe.check(page.onDisk() === "beta,outside,newest", "the save after a late read: " + page.onDisk()));
    start(overlapping, "alpha,beta,alph");
    step("a batch found by the reload", () => true, () => {
    NotificationRulesService.saveFailedChanged.connect(root.restoreOnFailure);
    editBatch();
  });
    step("the reload", () => page.settled, () => {
    checkCommitted("the reload");
    NotificationRulesService.save();
  });
    step("a save after it", () => page.settled, () => checkCommitted("a save after it"));
    start(overlapping, "alpha,beta,alph");
    step("a batch found by the retry", () => true, editBatch);
    // One turn, so that the retry reads the file before the watcher can.
    step("the failed batch", () => page.settled, () => {
    probe.check(page.failed, "the batch is not confirmed");
    page.writeText(root.committed);
    page.retry.activate();
  });
    step("the retry", () => page.settled, () => checkCommitted("the retry"));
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
