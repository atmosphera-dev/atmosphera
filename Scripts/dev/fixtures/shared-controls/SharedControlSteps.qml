import QtQuick
import QtTest

// Runs named steps in order: { name, act, until, settle }. act runs once, then
// until is polled. settle delays the first look by that many polls, for a step
// that shows something did not happen. The item also delivers real input to the
// window it is placed in.
Item {
  id: root
  property var steps: []
  property int failed: 0
  property int index: 0
  property int polls: 0
  property bool acting: false

  function run(list) {
    steps = list;
    timer.start();
  }

  // A pure check: compares by value.
  function same(name, actual, expected) {
    return {
      name: name,
      act: () => {
        const got = JSON.stringify(actual()), want = JSON.stringify(expected);
        if (got !== want)
          throw new Error("got " + got + ", want " + want);
      }
    };
  }

  function key(code, modifiers) {
    input.keyClick(code, modifiers ?? Qt.NoModifier, 0);
  }

  function click(item, x, y) {
    input.mouseClick(item, x ?? item.width / 2, y ?? item.height / 2, Qt.LeftButton, Qt.NoModifier, 0);
  }

  function press(item, x, y) {
    input.mousePress(item, x ?? item.width / 2, y ?? item.height / 2, Qt.LeftButton, Qt.NoModifier, 0);
  }

  function release(item, x, y) {
    input.mouseRelease(item, x ?? item.width / 2, y ?? item.height / 2, Qt.LeftButton, Qt.NoModifier, 0);
  }

  // Picks the item up at x, y and drops it further down, or up when the way is negative.
  function drag(item, x, y, way) {
    // Fixed coordinates: the item moves along with the pointer
    const window = item.Window.contentItem;
    const start = item.mapToItem(window, x, y);
    press(window, start.x, start.y);
    for (const part of [0.5, 1])
      input.mouseMove(window, start.x, start.y + way * part, 0, Qt.LeftButton, Qt.NoModifier);
    release(window, start.x, start.y + way);
  }

  // Every descendant that matches, depth first.
  function all(item, matches) {
    let found = [];
    const children = item?.children ?? [];
    for (let i = 0; i < children.length; i++) {
      if (matches(children[i]))
        found.push(children[i]);
      found = found.concat(all(children[i], matches));
    }
    return found;
  }

  function one(item, matches) {
    const found = all(item, matches);
    if (found.length !== 1)
      throw new Error("expected one matching item, found " + found.length);
    return found[0];
  }

  function finish(error) {
    if (error)
      failed++;
    console.log("STEP|" + JSON.stringify({
                                           name: steps[index].name,
                                           passed: !error,
                                           error: error
                                         }));
    polls = 0;
    if (++index < steps.length)
      return;
    timer.stop();
    console.log("STEPS_DONE|" + failed);
    Qt.exit(failed ? 1 : 0);
  }

  // Sending a key lets waiting events through, the timer's too. A poll from there
  // could end this step early, and the next one would then count without acting.
  function act(step) {
    acting = true;
    try {
      step.act();
    } finally {
      acting = false;
    }
  }

  function poll() {
    // Input needs an active window; the harness budget bounds the wait.
    if (acting || !root.Window.active)
      return;
    const step = steps[index];
    const settle = step.settle ?? 0;
    try {
      if (polls++ === 0 && step.act)
        act(step);
      if (step.until && (polls <= settle || !step.until())) {
        if (polls > settle + 100)
          finish("outcome never seen");
        return;
      }
    } catch (error) {
      finish(String(error));
      return;
    }
    finish("");
  }

  TestEvent {
    id: input
  }
  Timer {
    id: timer
    interval: 50
    repeat: true
    onTriggered: root.poll()
  }
}
