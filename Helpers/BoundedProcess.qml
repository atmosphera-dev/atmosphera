import QtQuick
import "OwnedProcess.js" as OwnedProcess

// Runs one command at a time and always reports how it ended. A command still
// running at the limit is asked to stop, then killed. Its result arrives only
// after it is gone, so the caller may start the next one straight away.
QtObject {
  id: root

  property int limit: 15000
  property int grace: 2000
  readonly property bool running: _call !== null
  property var _call: null

  readonly property Timer _timer: Timer {
    onTriggered: root._expire()
  }

  // Returns false, without calling `complete`, while a command is running.
  // `input`, if given, is all the command gets on stdin.
  function run(command, complete, input): bool {
    if (_call)
      return false;
    const call = {
      complete: complete,
      child: null,
      stopped: ""
    };
    _call = call;
    _timer.interval = limit;
    _timer.restart();
    const child = OwnedProcess.run(root, command, input, result => root._finish(call, result));
    if (_call === call)
      call.child = child;
    return true;
  }

  // End a command whose result is no longer wanted. `complete` still runs.
  function stop(reason): void {
    if (!_call || _call.stopped)
      return;
    _call.stopped = reason;
    _timer.interval = grace;
    _timer.restart();
    const call = _call;
    if (!call.child)
      return;
    call.child.running = false;
    // A start that Quickshell had not carried out yet ends without a signal.
    if (_call === call && !call.child.running) {
      call.child.destroy();
      _finish(call, {
                "stdout": "",
                "stderr": ""
              });
    }
  }

  function _expire(): void {
    if (!_call)
      return;
    if (!_call.stopped)
      stop("No answer from the command");
    else if (_call.child)
      _call.child.signal(9);
  }

  function _finish(call, result): void {
    if (_call !== call)
      return;
    _timer.stop();
    _call = null;
    if (call.stopped) {
      result.success = false;
      result.error = call.stopped;
    }
    call.complete(result);
  }
}
