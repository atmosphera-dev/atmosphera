import QtQuick
import Quickshell.Io

// Keeps one worker that answers requests for disk usage. Each answer names its
// request, so one that arrives after stop() or from an earlier worker is ignored.
QtObject {
  id: root

  required property var command

  signal sampled(var reply)
  signal failed(string error)

  property int _lastRequest: 0
  property int _waiting: 0 // The request without an answer yet
  property bool _again: false
  property bool _stopping: false

  readonly property Process _worker: Process {
    command: root.command
    stdinEnabled: true
    stdout: SplitParser {
      onRead: line => root._receive(line)
    }
    onRunningChanged: {
      if (!running)
        root._workerGone();
    }
  }

  // Requests made while one is waiting become a single one after it.
  function refresh(): void {
    if (_waiting || _stopping) {
      _again = true;
      return;
    }
    _again = false;
    _waiting = ++_lastRequest;
    if (!_worker.running)
      _worker.running = true;
    _worker.write(JSON.stringify({
                                   "id": _waiting
                                 }) + "\n");
  }

  function stop(): void {
    _waiting = 0;
    _again = false;
    _stopping = _worker.running;
    _worker.running = false;
  }

  function _receive(line: string): void {
    let reply = null;
    try {
      reply = JSON.parse(line);
    } catch (error) {}
    if (!_waiting || reply?.id !== _waiting)
      return;
    _waiting = 0;
    if (reply.error)
      failed(reply.error);
    else
      sampled(reply);
    if (_again)
      Qt.callLater(_refreshAgain);
  }

  function _refreshAgain(): void {
    if (_again)
      refresh();
  }

  // Also runs when the worker could not start. A lost worker is replaced by the
  // next refresh(), not at once, so that one that keeps failing cannot spin.
  function _workerGone(): void {
    const stopped = _stopping;
    const lost = _waiting !== 0;
    _stopping = false;
    _waiting = 0;
    if (lost)
      failed("The disk usage worker stopped");
    if (stopped)
      Qt.callLater(_refreshAgain);
    else
      _again = false;
  }
}
