pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Location

Singleton {
  id: root

  readonly property bool eventDriven: true
  readonly property string checkCalendarAvailableScript: Quickshell.shellDir + '/Scripts/python/src/calendar/check-calendar.py'
  readonly property string calendarEventsScript: Quickshell.shellDir + '/Scripts/python/src/calendar/calendar-events.py'
  readonly property bool _selected: CalendarService.available && CalendarService.dataProvider === root
  property int _requestId: 0
  property var _range: null
  property var _deliver: null

  function init() {
    availabilityCheckProcess.running = true;
  }

  function loadCalendars() {
    if (_selected)
      CalendarService.loadEvents();
  }

  function loadEvents(daysAhead, daysBehind, complete, now) {
    _range = {
      id: ++_requestId,
      start: Math.floor((now - daysBehind * 86400000) / 1000),
      end: Math.ceil((now + daysAhead * 86400000) / 1000)
    };
    _deliver = complete;
    if (stream.running)
      sendRange();
    else if (!retry.running)
      stream.running = true;
  }

  function sendRange(): void {
    if (_selected && _range && stream.processId > 0)
      stream.write(JSON.stringify(_range) + "\n");
  }

  function acceptSnapshot(line): void {
    if (!_selected || !_deliver)
      return;
    let snapshot;
    try {
      snapshot = JSON.parse(line);
      if (snapshot.id !== _range?.id)
        return;
      if (!Array.isArray(snapshot.calendars) || !Array.isArray(snapshot.events))
        throw new Error("Expected full calendar and event lists");
    } catch (error) {
      _deliver([], "Invalid EDS calendar snapshot: " + error);
      return;
    }
    CalendarService.setCalendars(snapshot.calendars);
    _deliver(snapshot.events, "");
  }

  function stopStream(): void {
    const previous = _deliver;
    _deliver = null;
    _range = null;
    retry.stop();
    stream.running = false;
    if (previous)
      previous([], "EDS calendar provider stopped");
  }

  function streamFailed(error): void {
    if (_selected && _deliver && !retry.running) {
      _deliver([], error);
      retry.restart();
    }
  }

  on_SelectedChanged: if (!_selected)
                        stopStream()

  // Process to check for evolution-data-server libraries
  Process {
    id: availabilityCheckProcess
    running: false
    command: ["sh", "-c", "command -v python3 >/dev/null 2>&1 && python3 " + root.checkCalendarAvailableScript + " || echo 'unavailable: python3 not installed'"]

    stdout: StdioCollector {
      onStreamFinished: {
        const result = text.trim();
        if (result === "available") {
          CalendarService.dataProvider = CalendarService.dataProvider || root;
          CalendarService.available = true;
        }

        if (root._selected) {
          Logger.i("Calendar", "EDS libraries available");
        } else if (!CalendarService.available && result !== "available") {
          Logger.w("Calendar", "EDS libraries not available: " + result);
          CalendarService.lastError = "Evolution Data Server libraries not installed";
        }
      }
    }

    stderr: StdioCollector {
      onStreamFinished: {
        if (text.trim() && !CalendarService.available) {
          Logger.d("Calendar", "Availability check error: " + text);
          CalendarService.lastError = "Failed to check library availability";
        }
      }
    }
  }

  Process {
    id: stream
    command: ["python3", "-B", root.calendarEventsScript, "--watch"]
    stdinEnabled: true
    onStarted: root.sendRange()
    onRunningChanged: if (!running && root._selected && root._deliver)
                        Qt.callLater(function checkStreamStart() {
                          if (!stream.running)
                            root.streamFailed("EDS calendar watcher did not start");
                        })
    stdout: SplitParser {
      onRead: line => root.acceptSnapshot(line)
    }
    stderr: SplitParser {
      onRead: line => Logger.w("Calendar", line)
    }
    onExited: code => root.streamFailed(`EDS calendar watcher exited (${code})`)
  }

  Timer {
    id: retry
    interval: 5000
    onTriggered: if (root._selected && root._range)
                   stream.running = true
  }
}
