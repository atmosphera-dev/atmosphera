#!/usr/bin/env python3
"""Guest-only: a poll that comes while a step still acts leaves the steps alone."""
from qml_tree import TreeTest, main

# Polls by hand. Sending a key does the same: it lets the runner's own timer through.
STEPS = r'''
  Component { id: fixtureSteps; FixtureSteps {} }
  Component { id: sharedSteps; SharedControlSteps {} }
  Window {
    id: window
    width: 100
    height: 100
    visible: true
    onActiveChanged: if (active) Qt.callLater(root.compare)
  }
  function acts(steps, index) {
    const order = [];
    steps.steps = [{name: "first", act: () => {
      if (order.push("first starts") === 1) {
        steps.poll();
        steps.poll();
      }
      order.push("first ends");
    }, until: () => true}, {name: "second", act: () => order.push("second"), until: () => true},
    {name: "broken", act: () => { throw new Error("broken"); }}].concat(Array(5).fill({name: "not reached", until: () => false}));
    const reached = [];
    for (let i = 0; i < 3; i++) {
      steps.poll();
      reached.push(steps[index]);
    }
    return [order, reached, steps.failed];
  }
  property bool compared: false
  function compare() {
    if (compared)
      return;
    compared = true;
    const expected = [["first starts", "first ends", "second"], [1, 2, 3], 1];
    check("FixtureSteps", acts(fixtureSteps.createObject(window.contentItem), "_index"), expected);
    check("SharedControlSteps", acts(sharedSteps.createObject(window.contentItem), "index"), expected);
    finish();
  }
'''


class StepReentryTest(TreeTest):
    def test_steps(self):
        tree = self.tree()
        tree.product("Scripts/dev/fixtures/FixtureSteps.qml", "Scripts/dev/fixtures/shared-controls/SharedControlSteps.qml")
        tree.shell('import QtQuick.Window\nimport "Scripts/dev/fixtures"\nimport "Scripts/dev/fixtures/shared-controls"', STEPS)
        self.assertShellPasses(tree)


if __name__ == "__main__":
    main()
