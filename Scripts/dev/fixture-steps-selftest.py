#!/usr/bin/env python3
"""Guest-only: when FixtureSteps waits for a step's outcome, and when it gives up."""
from qml_tree import TreeTest, main

# Polls by hand, so nothing here depends on time. The last step is never reached.
STEPS = r'''
  property bool working: false
  property bool outcome: false
  property var runner: null
  Component { id: runners; FixtureSteps {} }
  function poll(times) {
    for (let i = 0; i < times && runner._index === 0; i++)
      runner.poll();
  }
  // What became of a step after that many polls: still waiting, passed or failed
  function after(times, step) {
    runner = runners.createObject(root, {steps: [step, {name: "last"}]});
    poll(times);
    return runner._index === 0 ? "waiting" : runner.failed ? "failed" : "passed";
  }
  Component.onCompleted: {
    const step = extra => Object.assign({name: "step", until: () => outcome}, extra);
    const limit = 100;
    check("an outcome that doesn't come", [after(limit, step()), after(limit + 1, step())], ["waiting", "failed"]);
    check("settling comes on top", [after(limit + 5, step({settle: 5})), after(limit + 6, step({settle: 5}))], ["waiting", "failed"]);
    working = true;
    check("work that still runs is waited for", after(limit * 3, step({busy: () => working})), "waiting");
    working = false;
    poll(limit);
    check("all polls are left once it ends", [runner._index, runner.failed], [0, 0]);
    outcome = true;
    poll(1);
    check("and its outcome counts", [runner._index, runner.failed], [1, 0]);
    outcome = false;
    check("work that ends without the outcome fails", after(limit + 1, step({busy: () => working})), "failed");
    working = outcome = true;
    check("an outcome before the work ends", after(1, step({busy: () => working})), "passed");
    outcome = false;
    check("a check that throws fails at once", after(1, step({busy: () => { throw new Error("broken"); }})), "failed");
    finish();
  }
'''


class FixtureStepsTest(TreeTest):
    def test_steps(self):
        tree = self.tree()
        tree.product("Scripts/dev/fixtures/FixtureSteps.qml")
        tree.shell("import qs.Scripts.dev.fixtures", STEPS)
        self.assertShellPasses(tree)


if __name__ == "__main__":
    main()
