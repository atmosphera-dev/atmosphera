import QtQuick
import "../Location/Calendar/CalendarMonth.js" as CalendarMonth
import "PluginShellRequests.js" as ShellRequests
import "PluginSurface.js" as Surface
import qs.Services.Theming

QtObject {
  id: root

  required property string pluginId
  required property string pluginDir
  required property var manifest
  required property var pluginSettings
  required property var _themeSource
  property QtObject _themeLayout: null
  property var state: ({})
  property var translations: ({})
  property var layout: null
  property var hooks: null
  property Item boundary: null
  property bool active: false
  readonly property bool settingsReady: true
  readonly property QtObject theme: readTheme(_themeSource)
  readonly property var settingsView: pluginSettings
  readonly property bool stateLoaded: true
  readonly property string dataDir: ""
  readonly property var mainInstance: null
  readonly property var panelOpenScreen: null
  readonly property var _calendarRequests: new Map()

  readonly property IslandPluginTheme _neutralTheme: IslandPluginTheme {
    id: neutralTheme
    layout: root._themeLayout
  }

  function readTheme(source): QtObject {
    return source?.values ?? neutralTheme.values;
  }

  function contains(item): bool {
    if (!boundary || !(item instanceof Item))
      return false;
    for (let node = item; node; node = node.parent) {
      if (node === boundary)
        return true;
      if (node._pluginSurfaceIsland === true)
        return false;
    }
    return false;
  }

  function current(item): bool {
    return active && !!item?.visible && contains(item);
  }

  function anchorAccepted(anchor): bool {
    return !(anchor instanceof Item) || current(anchor);
  }

  function invoke(name, item, args): bool {
    if (!current(item))
      return false;
    const handler = hooks?.[name];
    // Qt 6.12's QML compiler crashes on an optional indexed call with spread arguments.
    return typeof handler === "function" && handler.apply(hooks, [item, ...args]) === true;
  }

  function callbackFor(item, callback, anchor = null): var {
    const api = root;
    return Surface.guardedCallback(callback, function currentOrigin() {
      return !!api && api.current(item) && api.anchorAccepted(anchor);
    });
  }

  function layoutFor(item: Item): var {
    // Available while candidate construction is hidden. Never walk up into
    // a host's surrounding native layout, or down into another island.
    return contains(item) ? layout : null;
  }

  function showContextMenu(item, rows, onTriggered, options: var): bool {
    const anchor = options?.anchor;
    return anchorAccepted(anchor) && invoke("showContextMenu", item, [typeof rows === "function" ? callbackFor(item, rows, anchor) : rows, callbackFor(item, onTriggered, anchor), options ?? null]);
  }

  function openSettings(item, options = null): bool {
    return invoke("openSettings", item, [options]);
  }

  function showToast(item, request: var): bool {
    // M4b detached requests have no visible island origin.
    if (!current(item) || !request || typeof request !== "object")
      return false;
    const local = Object.assign({}, request);
    if (request.action)
      local.action = Object.assign({}, request.action, {
                                     onTriggered: callbackFor(item, request.action.onTriggered)
                                   });
    return invoke("showToast", item, [local]);
  }

  function showTooltip(item, content, options: var): bool {
    return anchorAccepted(options?.anchor) && invoke("showTooltip", item, [content, options ?? null]);
  }

  function updateTooltip(item, content, anchor = null): bool {
    return anchorAccepted(anchor) && invoke("updateTooltip", item, [content, anchor]);
  }

  function hideTooltip(item, anchor = null, options = null): bool {
    return anchorAccepted(anchor) && invoke("hideTooltip", item, [anchor, options]);
  }

  function requestShellPanel(item, destination, options): bool {
    const request = ShellRequests.panelRequest(destination, options);
    return !!request && anchorAccepted(request.anchor) && invoke("requestShellPanel", item, [destination, request]);
  }

  function isShellPanelOpen(item, destination): bool {
    return !!ShellRequests.panelName(destination) && invoke("isShellPanelOpen", item, [destination]);
  }

  function requestLauncher(item, options = undefined, onClosed = undefined): bool {
    const request = ShellRequests.launcherRequest(options);
    return !!request && (onClosed === undefined || typeof onClosed === "function") && invoke("requestLauncher", item, [request, callbackFor(item, onClosed)]);
  }

  function prepareCapture(item, callback = undefined): bool {
    return typeof callback === "function" && invoke("prepareCapture", item, [callbackFor(item, callback)]);
  }

  function requestCalendarMonth(item: Item, options, callback): bool {
    const month = CalendarMonth.range(options);
    if (!month || typeof callback !== "function" || !current(item))
      return false;
    const request = {
      month,
      callback
    };
    _calendarRequests.set(item, request);
    const api = root;
    Qt.callLater(function deliverMonth() {
      api?._deliverCalendarMonth(item, request);
    });
    return true;
  }

  function _deliverCalendarMonth(item, request): void {
    if (_calendarRequests.get(item) !== request)
      return;
    if (!current(item)) {
      _calendarRequests.delete(item);
      return;
    }
    const month = request.month;
    let events = [], status = "ready";
    try {
      const feed = hooks?.calendarMonthAppointments;
      if (typeof feed === "function") {
        events = feed.call(hooks, item, Object.freeze({
                                                        year: month.year,
                                                        month: month.month
                                                      }));
        if (!Array.isArray(events))
          status = "error";
      }
    } catch (error) {
      status = "error";
    }
    // A host feed can synchronously close the island or replace this request.
    if (_calendarRequests.get(item) !== request)
      return;
    _calendarRequests.delete(item);
    if (current(item))
      request.callback(CalendarMonth.receipt(month, status, events));
  }

  function getConfig(key, fallback = undefined): var {
    return Object.prototype.hasOwnProperty.call(pluginSettings, key) ? pluginSettings[key] : fallback;
  }

  function tr(key, variables = null): string {
    return String(translations[key] ?? key).replace(/\{([^{}]+)\}/g, function replaceVariable(match, name) {
      return variables?.[name] ?? match;
    });
  }

  function trp(key, count, variables = null): string {
    return tr(hasTranslation(key + (count === 1 ? ".one" : ".other")) ? key + (count === 1 ? ".one" : ".other") : key, Object.assign({
                                                                                                                                       count
                                                                                                                                     }, variables));
  }

  function hasTranslation(key): bool {
    return Object.prototype.hasOwnProperty.call(translations, key);
  }

  // Same refusal for calls with no current visual origin, and for every
  // persistence or editor route for which an island has no authority.
  function refuse(): bool {
    return false;
  }

  readonly property var openPanel: refuse
  readonly property var togglePanel: refuse
  readonly property var closePanel: refuse
  readonly property var openLauncher: refuse
  readonly property var toggleLauncher: refuse
  readonly property var closeLauncher: refuse
  readonly property var withCurrentScreen: refuse
  readonly property var saveSettings: refuse
  readonly property var resetSettings: refuse
  readonly property var createSettingsEditor: refuse
  readonly property var createSettingsPreview: refuse
  readonly property var saveState: refuse
}
