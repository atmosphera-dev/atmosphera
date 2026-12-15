import QtQuick
import Quickshell

// One read boundary owns one failure debt. Commands never use this helper.
Scope {
  id: root
  required property bool live
  readonly property bool pending: attempt.running
  readonly property int interval: attempt.interval
  property int nextDelay: 250
  signal retryRequested

  Timer {
    id: attempt
    repeat: false
    onTriggered: root.dispatch()
  }
  onLiveChanged: {
    if (!live)
      cancelPending();
  }
  Component.onDestruction: cancelPending()

  function schedule() {
    if (!live || pending)
      return;
    attempt.interval = nextDelay;
    nextDelay = Math.min(nextDelay * 2, 30000);
    attempt.start();
  }
  function cancelPending() {
    attempt.stop();
  }
  function resetBackoff() {
    // A newer Get failure may own the timer while an older GetAll succeeds.
    nextDelay = 250;
  }
  function reset() {
    cancelPending();
    resetBackoff();
  }
  function dispatch() {
    cancelPending();
    if (live)
      retryRequested();
  }
}
