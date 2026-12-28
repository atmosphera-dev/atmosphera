import QtQuick

// Runs named steps in order. Each step acts once, then waits for its outcome:
// { name, act, until, settle, busy, detail }. "settle" holds the first check back
// for that many polls, for outcomes that say something did not happen. "busy" says
// that work the outcome needs, such as a save, still runs: however long it takes,
// it is not a missing outcome. Only the runner's budget ends work that never does.
Item {
  id: root

  property var steps: []
  property int failed: 0
  property int _index: 0
  property int _polls: 0
  property bool _acting: false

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

  // Polls after the settling ones in which the outcome could have come but didn't
  readonly property int limit: 100
  property int _missed: 0

  // Counts a poll without the outcome. Returns whether to give up on the step.
  function missed(step: var): bool {
    if (!step.busy?.())
      _missed++;
    return _missed > limit;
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
    _missed = 0;
    if (_index === steps.length) {
      timer.stop();
      console.log("STEPS_DONE|" + failed);
      Qt.exit(failed ? 1 : 0);
    }
  }

  // Sending a key lets waiting events through, the timer's too. A poll from there
  // would act a second time, such as press the key again.
  function act(step: var): void {
    _acting = true;
    try {
      step.act();
    } finally {
      _acting = false;
    }
  }

  function poll(): void {
    if (_acting)
      return;
    const step = steps[_index];
    try {
      if (_polls === 0 && step.act)
        act(step);
      _polls++;
      if (_polls <= (step.settle ?? 0))
        return;
      if (step.until()) {
        finishStep(step, true, "");
        return;
      }
      if (missed(step))
        finishStep(step, false, "outcome never seen");
    } catch (error) {
      finishStep(step, false, String(error));
    }
  }

  Timer {
    id: timer
    interval: 50
    repeat: true
    onTriggered: root.poll()
  }
}
