import QtQuick
import Quickshell.Io

// Runs one calendar query and always ends it. Starting the next one while a
// stopped query is still going away is fine: it runs after that.
Process {
  id: root
  required property var parseEvents
  property int limit: 120 * 1000
  property int grace: 2 * 1000
  property var _complete: null
  // The process still running belongs to a query that has already ended
  property bool _stopping: false

  readonly property Timer _deadline: Timer {
    onTriggered: root._expire()
  }

  function start(args, complete) {
    command = args;
    _complete = complete;
    running = true;
    if (!_stopping)
      _wait(limit);
    checkForStartFailure(complete);
  }

  // Ends the query at once. Its process gets a moment to clean up.
  function stop(reason) {
    if (running && !_stopping) {
      _stopping = true;
      _wait(grace);
    }
    running = false;
    finish([], reason);
  }

  function _wait(time) {
    _deadline.interval = time;
    _deadline.restart();
  }

  function _expire() {
    if (_stopping)
      signal(9);
    else
      stop("Calendar provider did not answer");
  }

  function finish(result, error) {
    if (!_stopping)
      _deadline.stop();
    const complete = _complete;
    _complete = null;
    if (complete)
      complete(result, error);
  }

  // FailedToStart may only emit runningChanged, not exited.
  function checkForStartFailure(complete) {
    Qt.callLater(function () {
      if (complete && root._complete === complete && !root.running)
        root.finish([], "Calendar provider did not start");
    });
  }

  stdout: StdioCollector {
    id: output
  }
  stderr: StdioCollector {
    id: errors
  }
  onRunningChanged: {
    if (running)
      return;
    if (_stopping) {
      _stopping = false;
      _deadline.stop();
      if (_complete)
        _wait(limit);
    }
    if (_complete)
      checkForStartFailure(_complete);
  }
  onExited: (code, status) => {
    if (_stopping)
      return;
    const error = errors.text.trim();
    // Providers signal incomplete snapshots with a failed exit. Stderr may
    // contain progress or warnings even when the snapshot is complete.
    if (code !== 0 || status !== 0) {
      finish([], error || `Calendar provider exited (${code}, ${status})`);
      return;
    }
    let events;
    try {
      events = parseEvents(output.text.trim());
      if (!Array.isArray(events))
        throw new Error("Expected an event list");
    } catch (e) {
      finish([], "Failed to parse calendar events: " + e);
      return;
    }
    finish(events, "");
  }
}
