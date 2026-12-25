import QtQuick

// Runs named steps in order. Each step acts once, then waits for its outcome:
// { name, act, until, settle, detail }. "settle" holds the first check back for
// that many polls, for outcomes that say something did not happen.
Item {
  id: root

  property var steps: []
  property int failed: 0
  property int _index: 0
  property int _polls: 0

  function start(list: var): void {
    steps = list;
    timer.start();
  }

  // A detail that throws must not keep its step from finishing
  function describe(step: var): var {
    try {
      return step.detail ? step.detail() : null;
    } catch (error) {
      return String(error);
    }
  }

  function finishStep(step: var, passed: bool, error: string): void {
    if (!passed)
      failed++;
    console.log("STEP|" + JSON.stringify({
                                           name: step.name,
                                           passed: passed,
                                           error: error,
                                           detail: describe(step)
                                         }));
    _index++;
    _polls = 0;
    if (_index === steps.length) {
      timer.stop();
      console.log("STEPS_DONE|" + failed);
      Qt.exit(failed ? 1 : 0);
    }
  }

  function poll(): void {
    const step = steps[_index];
    try {
      if (_polls === 0 && step.act)
        step.act();
      _polls++;
      if (_polls <= (step.settle ?? 0))
        return;
      if (step.until()) {
        finishStep(step, true, "");
        return;
      }
    } catch (error) {
      finishStep(step, false, String(error));
      return;
    }
    if (_polls > (step.settle ?? 0) + 100)
      finishStep(step, false, "outcome never seen");
  }

  Timer {
    id: timer
    interval: 50
    repeat: true
    onTriggered: root.poll()
  }
}
