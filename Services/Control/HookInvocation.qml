import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/HookCompletion.js" as HookCompletion

// One hook run: its own child, deadline and single terminal outcome.
// Overlapping runs share nothing, so one can never settle another.
Scope {
  id: root

  required property var command
  // 0 waits for the child without a deadline.
  property int timeoutMs: 0
  property int killGraceMs: 1000

  property bool _settled: false
  property bool _starting: false
  property bool _started: false
  property bool _timedOut: false

  signal finished(var outcome)

  function start() {
    _starting = true;
    child.command = command;
    child.running = true;
    if (timeoutMs > 0 && !_settled)
      deadline.start();
  }

  function settle(outcome) {
    if (_settled)
      return;
    _settled = true;
    deadline.stop();
    killGrace.stop();
    finished(outcome);
  }

  // Asking the child to stop is not its end; only its exit settles the run.
  function requestTimeout() {
    if (_settled || _timedOut)
      return;
    _timedOut = true;
    child.running = false;
    killGrace.start();
  }

  function forceStop() {
    // Process.signal() passes its current PID to kill(2); 0 would be a group.
    if (!_settled && _started && child.processId > 0)
      child.signal(9);
  }

  Timer {
    id: deadline
    interval: root.timeoutMs
    onTriggered: root.requestTimeout()
  }

  Timer {
    id: killGrace
    interval: root.killGraceMs
    onTriggered: root.forceStop()
  }

  Process {
    id: child
    onStarted: root._started = true
    onExited: (exitCode, exitStatus) => root.settle(HookCompletion.exited(root._timedOut, exitCode, exitStatus))
    onRunningChanged: {
      // A child that cannot start clears running without an exited signal.
      if (root._starting && !root._started && !running)
        root.settle(HookCompletion.failedToStart());
    }
  }
}
