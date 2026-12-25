pragma Singleton

import DBus 1.0
import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/CalendarDate.js" as CalendarDate
import "Calendar/CalendarMonth.js" as Month
import qs.Commons
import qs.Services.Location.Calendar
import qs.Services.System

Singleton {
  id: root

  // Core state
  property var events: ([])
  property bool loading: false
  property bool available: false
  property string lastError: ""
  property var calendars: ([])

  property var dataProvider: null
  // Not set at all until the settings are read
  readonly property bool _wanted: Settings.data.location.showCalendarEvents === true
  on_WantedChanged: Qt.callLater(root.checkAvailability)
  readonly property bool polling: available && dataProvider !== null && dataProvider.eventDriven !== true
  readonly property string _localDate: Qt.formatDate(Time.now, "yyyy-MM-dd")
  property var _ranges: new Map()
  readonly property var _monthRequests: new Map()
  property int _revision: 0
  property var _activeQuery: null
  property var _subscriptionQuery: null
  property int _pendingAhead: -1
  property int _pendingBehind: -1
  property bool _hasFreshEvents: false

  onAvailableChanged: {
    if (!available)
      ++_revision;
    else if (dataProvider)
      loadEvents();
    Qt.callLater(root._startEventQuery);
  }

  on_LocalDateChanged: if (available && dataProvider?.eventDriven === true)
                         loadEvents()
  onDataProviderChanged: {
    ++_revision;
    if (available && dataProvider)
      loadEvents();
    else
      Qt.callLater(root._startEventQuery);
  }

  // Persistent cache
  property string cacheFile: Settings.cacheDir + "calendar.json"

  // Cache file handling
  FileView {
    id: cacheFileView
    path: root.cacheFile
    printErrors: false

    JsonAdapter {
      id: cacheAdapter
      property var cachedEvents: ([])
      property var cachedCalendars: ([])
      property string lastUpdate: ""
    }

    onLoadFailed: {
      cacheAdapter.cachedEvents = ([]);
      cacheAdapter.cachedCalendars = ([]);
      cacheAdapter.lastUpdate = "";
    }

    onLoaded: {
      loadFromCache();
    }
  }

  Component.onCompleted: {
    Logger.i("Calendar", "Service started");
    loadFromCache();
    checkAvailability();
  }

  // Save cache with debounce
  Timer {
    id: saveDebounce
    interval: 1000
    onTriggered: cacheFileView.writeAdapter()
  }

  function setEvents(newEvents) {
    _hasFreshEvents = true;
    root.events = newEvents;
    cacheAdapter.cachedEvents = newEvents;
    cacheAdapter.lastUpdate = new Date().toISOString();
    saveCache();
  }

  function setCalendars(newCalendars) {
    root.calendars = newCalendars;
    cacheAdapter.cachedCalendars = newCalendars;
    saveCache();
  }

  function saveCache() {
    saveDebounce.restart();
  }

  // Load events and calendars from cache
  function loadFromCache() {
    // Rows of an older version count as no cache: the next refresh replaces them
    if (!_hasFreshEvents && cacheAdapter.cachedEvents && cacheAdapter.cachedEvents.length > 0 && CalendarDate.areComplete(cacheAdapter.cachedEvents)) {
      root.events = cacheAdapter.cachedEvents;
      Logger.d("Calendar", `Loaded ${cacheAdapter.cachedEvents.length} cached event(s)`);
    }

    if (cacheAdapter.cachedCalendars && cacheAdapter.cachedCalendars.length > 0) {
      root.calendars = cacheAdapter.cachedCalendars;
      Logger.d("Calendar", `Loaded ${cacheAdapter.cachedCalendars.length} cached calendar(s)`);
    }

    if (cacheAdapter.lastUpdate) {
      Logger.d("Calendar", `Cache last updated: ${cacheAdapter.lastUpdate}`);
    }
  }

  // Auto-refresh timer (every 5 minutes)
  Timer {
    id: refreshTimer
    interval: 300000
    running: root.polling
    repeat: true
    onTriggered: loadEvents()
  }

  // Evolution Data Server announces itself, also when it was installed after the
  // shell started. Khal can't, so opening a calendar looks for it again.
  DBusServiceWatcher {
    connection: SessionBus
    service: "org.gnome.evolution.dataserver.Sources5"
    onOwnerChanged: (oldOwner, newOwner) => {
      if (newOwner)
        root.checkAvailability();
    }
  }

  // Looks for a provider unless one is in use. A check already running is not
  // started twice.
  function checkAvailability() {
    if (!_wanted) {
      withdrawProvider();
      return;
    }
    if (root.available)
      return;

    Khal.init();
    EvolutionDataServer.init();
  }

  // The query of a withdrawn provider must not hold up the next one
  function releaseQuery() {
    _activeQuery = null;
    _subscriptionQuery = null;
    loading = false;
  }

  function withdrawProvider() {
    releaseQuery();
    root.available = false;
    root.dataProvider = null;
    root.events = ([]);
    root.calendars = ([]);
  }

  // The first provider found is used. Returns whether that is this one, so a
  // late answer neither replaces it nor turns events back on.
  function providerFound(provider): bool {
    if (!_wanted)
      return false;
    root.dataProvider = root.dataProvider || provider;
    root.available = true;
    return root.dataProvider === provider;
  }

  function providerMissing(message) {
    if (_wanted && !root.available)
      root.lastError = message;
  }

  function loadCalendars() {
    if (!root.available || !dataProvider) {
      return;
    }

    dataProvider.loadCalendars();
  }
  // Every refresh covers the normal window and each live projection's range.
  // A successful snapshot replaces the previous one, including real deletions.
  function setEventRange(owner, first, last) {
    const start = Number(first), end = Number(last);
    if (!owner || !Number.isFinite(start) || !Number.isFinite(end) || start >= end)
      return;
    const previous = _ranges.get(owner);
    if (previous?.start === start && previous?.end === end)
      return;
    _ranges.set(owner, {
                  start: start,
                  end: end
                });
    ++_revision;
    if (_wanted)
      checkAvailability();
    loadEvents();
  }

  function clearEventRange(owner) {
    if (!_ranges.delete(owner))
      return;
    ++_revision;
    // Invalidate work already in flight, without issuing a request just for a
    // closed view. An in-flight query must be replaced for surviving views.
    if (dataProvider?.eventDriven === true || (_activeQuery && _ranges.size))
      loadEvents();
  }

  function loadEvents(daysAhead = 31, daysBehind = 14) {
    _pendingAhead = Math.max(_pendingAhead, daysAhead);
    _pendingBehind = Math.max(_pendingBehind, daysBehind);
    Qt.callLater(root._startEventQuery);
  }

  function requestMonth(origin, options, callback, current): bool {
    const month = Month.range(options);
    if (!origin || !month || typeof callback !== "function" || typeof current !== "function" || !current())
      return false;
    _monthRequests.set(origin, {
                         month,
                         callback,
                         current
                       });
    Qt.callLater(root._startEventQuery);
    return true;
  }

  function _dropStaleMonthRequests(): void {
    for (const [origin, ticket] of _monthRequests) {
      if (!origin || !ticket.current())
        _monthRequests.delete(origin);
    }
  }

  function _settleMonthRequests(query, status, events): void {
    // Receipts can submit replacements or invalidate the active provider.
    // Iterate a snapshot but check each live ticket and revision at delivery.
    const revision = _revision;
    for (const [origin, ticket] of Array.from(_monthRequests.entries())) {
      if (revision !== _revision)
        return;
      if (_monthRequests.get(origin) !== ticket)
        continue;
      const month = ticket.month;
      if (query && (month.start < query.start || month.end > query.end))
        continue;
      _monthRequests.delete(origin);
      if (!origin || !ticket.current())
        continue;
      try {
        ticket.callback(Month.receipt(month, status, events));
      } catch (error) {
        Logger.w("Calendar", "Calendar month callback failed: " + error);
      }
    }
  }

  function _startEventQuery() {
    if (!available || !dataProvider) {
      _settleMonthRequests(null, "unavailable", []);
      return;
    }
    if (_activeQuery)
      return;
    _dropStaleMonthRequests();
    if (_pendingAhead < 0 && !_monthRequests.size)
      return;
    const now = Date.now(), day = 86400000;
    let ahead = Math.max(31, _pendingAhead), behind = Math.max(14, _pendingBehind);
    for (const range of _ranges.values()) {
      ahead = Math.max(ahead, Math.ceil((range.end - now) / day));
      behind = Math.max(behind, Math.ceil((now - range.start) / day));
    }
    for (const ticket of _monthRequests.values()) {
      // Khal rounds the start down to a local date and uses a day count;
      // leave a day at the far edge for that rounding and DST changes.
      ahead = Math.max(ahead, Math.ceil((ticket.month.end - now) / day) + 1);
      behind = Math.max(behind, Math.ceil((now - ticket.month.start) / day));
    }
    _pendingAhead = _pendingBehind = -1;
    const query = {
      revision: _revision,
      start: now - behind * day,
      end: now + (ahead - 1) * day
    };
    _activeQuery = query;
    _subscriptionQuery = dataProvider.eventDriven === true ? query : null;
    loading = true;
    lastError = "";
    dataProvider.loadEvents(ahead, behind, function complete(result, error) {
      root._finishEventQuery(query, result, error);
    }, now);
  }

  function _finishEventQuery(query, result, error) {
    const initial = _activeQuery === query;
    if (!initial && _subscriptionQuery !== query)
      return;
    if (initial) {
      _activeQuery = null;
      loading = false;
    }
    if (available && query.revision === _revision) {
      lastError = error || "";
      if (error) {
        Logger.w("Calendar", error);
      } else {
        setEvents(result);
      }
      if (initial && available && dataProvider && query.revision === _revision)
        _settleMonthRequests(query, error ? "error" : "ready", result);
    }
    if (initial)
      Qt.callLater(root._startEventQuery);
  }
}
