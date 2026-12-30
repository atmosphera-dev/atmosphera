pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/BarMonitors.js" as BarMonitors
import qs.Commons
import qs.Services.Compositor
import qs.Services.UI

Singleton {
  id: root

  // Whether always-visible bars, and frames without a bar, are turned on. The bar
  // commands switch them all together. An auto-hiding bar has its own hidden state
  // instead, so turning the others off never stops it from revealing on hover.
  property bool isVisible: true

  readonly property bool hiddenByOverview: Settings.data.bar.hideOnOverview && CompositorService.overviewActive
  readonly property bool anyBarTurnedOn: isVisible || autoHideBarTokens().length > 0

  // The bar or its frame has a new surface that takes a row of this output's edge.
  signal rowPlaced(string screenName)

  // Whether settings put the bar or its frame on this output
  function isBarMonitor(screenName: string): bool {
    return BarMonitors.includes(Settings.data.bar.monitors, screenName);
  }

  function isBarTurnedOn(screenName: string): bool {
    return isVisible || barState(barTokenForScreen(screenName))?.mode === "auto_hide";
  }

  // Whether this output's bar may be on screen. An auto-hiding bar can still be hidden.
  function isBarAllowed(screenName: string): bool {
    return !hiddenByOverview && isBarMonitor(screenName) && isBarTurnedOn(screenName);
  }

  // Whether the bar and its frame keep windows off this output's edges. One that
  // auto-hides doesn't, nor does one that windows go under. Hiding for the overview
  // changes nothing: windows must not move into the bar's place there.
  function reservesSpace(screenName: string): bool {
    return isVisible && isBarConfigured(screenName) && !["auto_hide", "non_exclusive"].includes(Settings.getBarDisplayModeForScreen(screenName));
  }

  // How far the bar reaches from the edge of the screen, whether it reserves that or not.
  function barDepth(screenName: string): real {
    const vertical = ["left", "right"].includes(Settings.getBarPositionForScreen(screenName));
    const margin = vertical ? Settings.data.bar.marginHorizontal : Settings.data.bar.marginVertical;
    return Style.getBarHeightForScreen(screenName) + (Settings.data.bar.barType === "floating" ? Math.ceil(margin) : 0);
  }

  readonly property string globalBarEdge: Settings.getBarPositionForScreen()

  // One row per live bar window, newest per output: { token, window, screen, screenName }.
  // Only registration changes it, so placement readers don't follow hover.
  property var _barOwners: []
  // Token -> { mode, hidden, hovered, ready }. A retired token has no entry,
  // so a late timer or pointer event from an old window changes nothing.
  property var _barStates: ({})
  property int _lastBarToken: 0

  // Whether settings give this output a bar, whether or not its window exists yet.
  function isBarConfigured(screenName: string): bool {
    return screenName !== "" && isBarMonitor(screenName) && Settings.getBarPositionForScreen(screenName) !== "none";
  }

  // Returns the token this window must present to change its bar's state, or 0
  // while it has no output. Registering again after an output change retires
  // the previous token.
  function registerBarContentWindow(window: QtObject): int {
    const screen = window?.screen ?? null;
    const existing = _barOwners.find(owner => owner.window === window);
    if (existing && existing.screen === screen)
      return existing.token;
    if (existing)
      unregisterBarContentWindow(existing.token);
    const screenName = screen?.name || "";
    if (!screenName)
      return 0;
    const replaced = _barOwners.find(owner => owner.screenName === screenName);
    if (replaced)
      unregisterBarContentWindow(replaced.token);
    const token = ++_lastBarToken;
    const mode = Settings.getBarDisplayModeForScreen(screenName);
    // State first: a reader that finds the owner must also find its state.
    _barStates = Object.assign({}, _barStates, {
                                 [token]: Object.freeze({
                                                          mode: mode,
                                                          hidden: mode === "auto_hide",
                                                          hovered: false,
                                                          ready: false
                                                        })
                               });
    _barOwners = [..._barOwners, Object.freeze({
                                                 token: token,
                                                 window: window,
                                                 screen: screen,
                                                 screenName: screenName
                                               })];
    return token;
  }

  function unregisterBarContentWindow(token: int): void {
    if (!_barStates[token])
      return;
    _barOwners = _barOwners.filter(owner => owner.token !== token);
    const states = Object.assign({}, _barStates);
    delete states[token];
    _barStates = states;
  }

  // The state published for one window, or null once it is retired.
  function barState(token: int): var {
    return _barStates[token] ?? null;
  }

  function barTokenForScreen(screenName: string): int {
    return _barOwners.find(owner => owner.screenName === screenName)?.token ?? 0;
  }

  // Returns whether a live bar's state actually changed.
  function _updateBarState(token: int, changes: var): bool {
    const state = _barStates[token];
    if (!state || !Object.keys(changes).some(key => state[key] !== changes[key]))
      return false;
    _barStates = Object.assign({}, _barStates, {
                                 [token]: Object.freeze(Object.assign({}, state, changes))
                               });
    return true;
  }

  function barPlacementFor(screenName: string): var {
    // Read the same properties that size and show the actual bar surface.
    // Keep the window and its mutable state inside the shell.
    for (const owner of _barOwners) {
      const window = owner.window;
      if (window?.screen?.name === screenName && window.visible)
        return Object.freeze({
                               edge: window.barPosition,
                               thickness: window.barHeight,
                               showCapsule: window.widgetLayout?.showCapsule ?? false,
                               showOutline: window.widgetLayout?.showOutline ?? false
                             });
    }
    return Object.freeze({
                           edge: "none",
                           thickness: 0,
                           showCapsule: false,
                           showOutline: false
                         });
  }

  // Revision counter - increment when widget list structure changes (add/remove/reorder)
  // This triggers Bar.qml to re-sync its ListModels
  property int widgetsRevision: 0

  // Registry to store actual widget instances
  // Key format: "screenName|section|widgetId|index"
  property var widgetInstances: ({})

  signal activeWidgetsChanged
  // Also sent without a change of hover, to start an unhovered bar's hide delay.
  signal barHoverStateChanged(int token, bool hovered)

  // Whether any popup menu window is presenting content (prevents auto-hide)
  readonly property bool popupOpen: _popupDemands.length > 0
  property var _popupDemands: []
  property int _lastPopupDemand: 0

  // Each presentation holds its own demand, so closing one never ends another's.
  function acquirePopupDemand(): int {
    const demand = ++_lastPopupDemand;
    _popupDemands = _popupDemands.concat(demand);
    return demand;
  }

  function releasePopupDemand(demand: int): void {
    if (_popupDemands.includes(demand))
      _popupDemands = _popupDemands.filter(other => other !== demand);
  }

  function setBarHovered(token: int, hovered: bool): void {
    if (_updateBarState(token, {
                          hovered: hovered
                        }))
      barHoverStateChanged(token, hovered);
  }

  function setBarHidden(token: int, hidden: bool): void {
    _updateBarState(token, {
                      hidden: hidden
                    });
  }

  function setBarReady(token: int): void {
    if (_updateBarState(token, {
                          ready: true
                        }))
      Logger.d("BarService", "Bar is ready:", token);
  }

  // Every live auto-hide bar, including ones the pointer never reached.
  function autoHideBarTokens(): var {
    return _barOwners.map(owner => owner.token).filter(token => _barStates[token].mode === "auto_hide");
  }

  // Reveal one bar and let its own hide delay run unless it is hovered.
  function revealBriefly(token: int): void {
    setBarHidden(token, false);
    if (barState(token)?.hovered === false)
      barHoverStateChanged(token, false);
  }

  // Whether isVisible decides about anything: a bar that doesn't auto-hide, or a
  // frame on an output without a bar. Before any bar window exists it decides how
  // the first ones start.
  function switchedBarsExist(): bool {
    return _barOwners.length === 0 || _barOwners.some(owner => _barStates[owner.token].mode !== "auto_hide") || (Settings.data.bar.barType === "framed" && Quickshell.screens.some(screen => isBarMonitor(screen.name) && !barTokenForScreen(screen.name)));
  }

  // The bars the last toggle hid, so that the next one brings back the same ones
  property var _toggledOff: null

  // Whether one bar is out. An auto-hiding one has its own state, isVisible
  // switches every other one.
  function isBarOut(token: int): bool {
    const state = barState(token);
    return state?.mode === "auto_hide" ? !state.hidden : state !== null && isVisible;
  }

  // The bars that are out. A frame on an output without a bar is switched too,
  // but has no token.
  function shownBars(): var {
    return {
      switched: isVisible && switchedBarsExist(),
      tokens: _barOwners.map(owner => owner.token).filter(token => isBarOut(token))
    };
  }

  // What is left of the bars the last toggle hid. Empty if another command came since.
  // tokens are the ones that auto-hide by now, whatever they did when they were hidden.
  function barsToRestore(): var {
    return {
      switched: (_toggledOff?.switched ?? false) && switchedBarsExist(),
      tokens: (_toggledOff?.tokens ?? []).filter(token => barState(token)?.mode === "auto_hide")
    };
  }

  function hasBars(bars: var): bool {
    return bars.switched || bars.tokens.length > 0;
  }

  // Hide every bar if any is out. Otherwise bring back the ones the last toggle
  // hid, or show every bar if there are none.
  function toggleVisibility() {
    const shown = shownBars();
    if (hasBars(shown)) {
      hide();
      _toggledOff = shown;
      return;
    }
    const restored = barsToRestore();
    if (!hasBars(restored)) {
      show();
      return;
    }
    // Also when none of the bars it switched off is a switched one by now: a bar
    // that stops auto-hiding later must not find itself turned off.
    if (_toggledOff.switched)
      isVisible = true;
    _toggledOff = null;
    for (const token of restored.tokens)
      setBarHidden(token, false);
  }

  // Show every bar. An auto-hiding one stays until the user hovers and moves away.
  function show() {
    _toggledOff = null;
    for (const token of autoHideBarTokens())
      setBarHidden(token, false);
    isVisible = true;
  }

  // Hide every bar. Auto-hiding ones still reveal on hover.
  function hide() {
    _toggledOff = null;
    for (const token of autoHideBarTokens())
      setBarHidden(token, true);
    if (switchedBarsExist())
      isVisible = false;
  }

  // Temporarily show the bar, then auto-hide after the configured delay.
  function peek() {
    for (const token of autoHideBarTokens())
      revealBriefly(token);
  }

  Component.onCompleted: {
    Logger.i("BarService", "Service started");
  }

  // Bump widgetsRevision when settings are reloaded from an external file change
  // so Bar.qml re-syncs its widget ListModels with the updated widget configuration
  Connections {
    target: Settings
    function onSettingsReloaded() {
      Logger.d("BarService", "Settings reloaded externally, bumping widgetsRevision");
      root.widgetsRevision++;
    }
  }

  // Entering auto-hide hides a bar and leaving it shows the bar. Settings
  // changes that keep a bar's mode leave its current visibility alone.
  function reconcileBarModes(): void {
    for (const owner of _barOwners) {
      const mode = Settings.getBarDisplayModeForScreen(owner.screenName);
      if (mode !== _barStates[owner.token]?.mode)
        _updateBarState(owner.token, {
                          mode: mode,
                          hidden: mode === "auto_hide"
                        });
    }
  }

  Connections {
    target: Settings.data.bar
    function onDisplayModeChanged() {
      root.reconcileBarModes();
    }
    function onScreenOverridesChanged() {
      root.reconcileBarModes();
    }
  }

  // Track last workspace ID to detect actual workspace changes
  property var lastWorkspaceId: null

  // Debounce rapid workspace switches to reduce load/unload races (SIGSEGV in QV4)
  property int _pendingWorkspaceBar: 0

  Timer {
    id: workspaceDebounceTimer
    interval: 80
    repeat: false
    onTriggered: {
      const token = root._pendingWorkspaceBar;
      root._pendingWorkspaceBar = 0;
      if (root.revealsOnWorkspaceSwitch(token))
        root.revealBriefly(token);
    }
  }

  // Whether a workspace switch may reveal this bar: the option is on and the bar
  // auto-hides on its own output, whatever the other outputs do.
  function revealsOnWorkspaceSwitch(token: int): bool {
    return Settings.data.bar.showOnWorkspaceSwitch && barState(token)?.mode === "auto_hide";
  }

  // Reveal the bar on the focused workspace's output. Every switch replaces the
  // previous one's reveal, also when its own output has nothing to reveal.
  function followWorkspace(workspace: var): void {
    if (!workspace?.output || workspace.id === lastWorkspaceId)
      return;
    lastWorkspaceId = workspace.id;
    Logger.d("BarService", "Workspace switched to:", workspace.id, "on screen:", workspace.output);

    const token = barTokenForScreen(workspace.output);
    _pendingWorkspaceBar = revealsOnWorkspaceSwitch(token) ? token : 0;
    // Debounce: rapid switches (e.g. external monitor ↔ laptop) cause overlapping
    // bar load/unload; 80ms delay coalesces them and reduces QV4 incubation races
    if (_pendingWorkspaceBar)
      workspaceDebounceTimer.restart();
    else
      workspaceDebounceTimer.stop();
  }

  Connections {
    target: CompositorService
    function onWorkspaceChanged() {
      root.followWorkspace(CompositorService.getCurrentWorkspace());
    }
  }

  // Function for the Dock to check if the bar is ready
  function isBarReady(screenName: string): bool {
    return barState(barTokenForScreen(screenName))?.ready ?? false;
  }

  // Register a widget instance
  function registerWidget(screenName, section, widgetId, index, instance) {
    const key = [screenName, section, widgetId, index].join("|");
    widgetInstances[key] = {
      "key": key,
      "screenName": screenName,
      "section": section,
      "widgetId": widgetId,
      "index": index,
      "instance": instance
    };

    Logger.d("BarService", "Registered widget:", key);
    root.activeWidgetsChanged();
  }

  // Unregister a widget instance
  function unregisterWidget(screenName, section, widgetId, index) {
    const key = [screenName, section, widgetId, index].join("|");
    delete widgetInstances[key];
    Logger.d("BarService", "Unregistered widget:", key);
    root.activeWidgetsChanged();
  }

  // Lookup a specific widget instance (returns the actual QML instance)
  function lookupWidget(widgetId, screenName = null, section = null, index = null) {
    // If looking for a specific instance
    if (screenName && section !== null) {
      for (var key in widgetInstances) {
        var widget = widgetInstances[key];
        if (!widget)
          continue;
        if (widget.widgetId === widgetId && widget.screenName === screenName && widget.section === section) {
          if (index === null) {
            return widget.instance;
          } else if (widget.index == index) {
            return widget.instance;
          }
        }
      }
    }

    // Return first match if no specific screen/section specified
    for (var key in widgetInstances) {
      var widget = widgetInstances[key];
      if (!widget)
        continue;
      if (widget.widgetId === widgetId) {
        if (!screenName || widget.screenName === screenName) {
          if (section === null || widget.section === section) {
            return widget.instance;
          }
        }
      }
    }

    return undefined;
  }

  // Get all instances of a widget type
  function getAllWidgetInstances(widgetId = null, screenName = null, section = null) {
    var instances = [];

    for (var key in widgetInstances) {
      var widget = widgetInstances[key];
      if (!widget)
        continue;

      var matches = true;
      if (widgetId && widget.widgetId !== widgetId)
        matches = false;
      if (screenName && widget.screenName !== screenName)
        matches = false;
      if (section !== null && widget.section !== section)
        matches = false;

      if (matches) {
        instances.push(widget.instance);
      }
    }

    return instances;
  }

  // Get widget with full metadata
  function getWidgetWithMetadata(widgetId, screenName = null, section = null) {
    for (var key in widgetInstances) {
      var widget = widgetInstances[key];
      if (!widget)
        continue;
      if (widget.widgetId === widgetId) {
        if (!screenName || widget.screenName === screenName) {
          if (section === null || widget.section === section) {
            return widget;
          }
        }
      }
    }
    return undefined;
  }

  // Get all widgets in a specific section
  function getWidgetsBySection(section, screenName = null) {
    var widgetEntries = [];

    for (var key in widgetInstances) {
      var widget = widgetInstances[key];
      if (!widget)
        continue;
      if (widget.section === section) {
        if (!screenName || widget.screenName === screenName) {
          widgetEntries.push(widget);
        }
      }
    }

    // Sort by index to maintain order
    widgetEntries.sort(function (a, b) {
      return (a.index || 0) - (b.index || 0);
    });

    // Return just the instances
    return widgetEntries.map(function (w) {
      return w.instance;
    });
  }

  // Get all registered widgets (for debugging)
  function getAllRegisteredWidgets() {
    var result = [];
    for (var key in widgetInstances) {
      var widget = widgetInstances[key];
      if (!widget)
        continue;
      result.push({
                    "key": key,
                    "widgetId": widget.widgetId,
                    "section": widget.section,
                    "screenName": widget.screenName,
                    "index": widget.index
                  });
    }
    return result;
  }

  // Check if a widget type exists in a section
  function hasWidget(widgetId, section = null, screenName = null) {
    for (var key in widgetInstances) {
      var widget = widgetInstances[key];
      if (!widget)
        continue;
      if (widget.widgetId === widgetId) {
        if (section === null || widget.section === section) {
          if (!screenName || widget.screenName === screenName) {
            return true;
          }
        }
      }
    }
    return false;
  }

  // Unregister all widget instances for a plugin (used during hot reload)
  // Note: We don't destroy instances here - the Loader manages that when the component is unregistered
  function destroyPluginWidgetInstances(pluginId) {
    var widgetId = "plugin:" + pluginId;
    var keysToRemove = [];

    // Find all instances of this plugin's widget
    for (var key in widgetInstances) {
      var widget = widgetInstances[key];
      if (widget && widget.widgetId === widgetId) {
        keysToRemove.push(key);
        Logger.d("BarService", "Unregistering plugin widget instance:", key);
      }
    }

    // Remove from registry
    for (var i = 0; i < keysToRemove.length; i++) {
      delete widgetInstances[keysToRemove[i]];
    }

    if (keysToRemove.length > 0) {
      Logger.i("BarService", "Unregistered", keysToRemove.length, "instance(s) of plugin widget:", widgetId);
      root.activeWidgetsChanged();
    }
  }

  // Get pill direction for a widget instance
  function getPillDirection(widgetInstance) {
    try {
      if (widgetInstance.section === "left") {
        return false;
      } else if (widgetInstance.section === "right") {
        return true;
      } else {
        // middle section
        const visualIndex = widgetInstance.visualWidgetIndex >= 0 ? widgetInstance.visualWidgetIndex : widgetInstance.sectionWidgetIndex;
        return visualIndex < widgetInstance.sectionWidgetsCount / 2;
      }
    } catch (e) {
      Logger.e(e);
    }
    return true;
  }

  function pillTooltipSide(layout, tooltipApi, screen): var {
    return layout?.tooltipDirection ?? (tooltipApi ? undefined : getTooltipDirection(screen?.name));
  }

  function getTooltipDirection(screenName) {
    const position = Settings.getBarPositionForScreen(screenName);
    switch (position) {
    case "right":
      return "left";
    case "left":
      return "right";
    case "bottom":
      return "top";
    default:
      return "bottom";
    }
  }

  // Helper to close any existing dialogs in a popup menu window
  function closeExistingDialogs(popupMenuWindow) {
    if (popupMenuWindow && popupMenuWindow.hasDialog)
      return popupMenuWindow.close();
    return true;
  }

  // Capture the displayed owner before asynchronous component creation. A widget
  // type is repeatable, so its id alone cannot fence a retained row index.
  function createWidgetSettingsEditor(screenName, section, index, expectedWidgetId) {
    function sharesWidgets() {
      return Settings.getBarWidgetsForScreen(screenName) === Settings.data.bar.widgets;
    }
    const shared = sharesWidgets();
    var ownerPath = shared ? ["bar", "widgets", section] : ["bar", "screenOverrides"];
    var commands = null;
    if (shared) {
      commands = Settings.createRecordListEditor(ownerPath, []);
    } else {
      var monitors = Settings.data.bar.screenOverrides;
      for (var i = 0; i < monitors.length; ++i) {
        if (monitors[i].name === screenName) {
          commands = Settings.createRecordListEditor(ownerPath, [
                                                       {
                                                         index: i
                                                       },
                                                       {
                                                         key: "widgets"
                                                       },
                                                       {
                                                         key: section
                                                       }
                                                     ]);
          break;
        }
      }
    }
    if (!commands || !Number.isSafeInteger(index) || index < 0 || index >= commands.initialValue.length)
      return null;
    var initial = commands.initialValue[index];
    // Fence cross-type mismatches when the caller knows the rendered widget ID.
    if (!initial || (expectedWidgetId && initial.id !== expectedWidgetId))
      return null;
    function fail(code, callback) {
      Qt.callLater(function () {
        if (typeof callback === "function")
          callback({
                     status: "failed",
                     error: {
                       code: code
                     }
                   });
      });
      return false;
    }
    return {
      initialValue: initial,
      submit: function (fields, callback) {
        if (sharesWidgets() !== shared)
          return fail("list-edit-conflict", callback);
        if (!fields || typeof fields !== "object" || Array.isArray(fields))
          return fail("list-edit-input", callback);
        // This interface accepts field intent, not a replacement display row.
        // Legacy widget pages still include their unchanged id in the signal.
        var edits = Object.keys(fields).filter(function (key) {
          return key !== "id";
        }).map(function (key) {
          return {
            op: "set",
            index: index,
            field: key,
            value: fields[key]
          };
        });
        if (!edits.length)
          return fail("list-edit-operation", callback);
        return commands.submit(edits, function (result) {
          if (result.status !== "admitted" || result.refreshState !== "current") {
            if (typeof callback === "function")
              callback({
                         status: "failed",
                         error: result.error || {
                           code: "list-edit-conflict"
                         }
                       });
            return;
          }
          Settings.saveSelected([ownerPath], callback);
        }, function () {
          return sharesWidgets() === shared;
        });
      },
      detach: function () {
        commands.detach();
      }
    };
  }

  // Immediate callers capture at submission. Dialog callbacks pass the original
  // editor, including on a failed-save retry; never recapture a newer generation.
  function updateWidgetSettings(screenName, section, index, fields, callback, capturedEditor) {
    var editor = capturedEditor || root.createWidgetSettingsEditor(screenName, section, index);
    if (!editor) {
      Qt.callLater(function () {
        if (typeof callback === "function")
          callback({
                     status: "failed",
                     error: {
                       code: "list-edit-conflict"
                     }
                   });
      });
      return false;
    }
    return editor.submit(fields, callback);
  }

  // Parameters:
  //   screen: The screen to show the dialog on
  //   section: Section id ("left", "center", "right")
  //   index: Widget index in section
  //   widgetId: Widget type id (e.g., "Volume")
  //   widgetData: Current widget settings object
  function openWidgetSettings(screen, section, index, widgetId, widgetData) {
    // Get the popup menu window to use as parent (avoids clipping issues with bar height)
    var popupMenuWindow = PanelService.getPopupMenuWindow(screen);
    if (!popupMenuWindow) {
      Logger.e("BarService", "No popup menu window found for screen");
      return;
    }

    // Close any existing dialogs first to prevent stacking
    if (!closeExistingDialogs(popupMenuWindow))
      return false;
    var generation = popupMenuWindow.requestPresentation();

    if (PanelService.openedPanel) {
      PanelService.openedPanel.close();
    }

    var screenName = screen?.name || "";
    var editor = root.createWidgetSettingsEditor(screenName, section, index, widgetId);
    if (!editor)
      return;

    var component = Qt.createComponent(Quickshell.shellDir + "/Modules/Panels/Settings/Bar/BarWidgetSettingsDialog.qml");

    function instantiateAndOpen() {
      // Use dialogParent (Item) instead of window directly for proper Popup anchoring
      var dialog = component.createObject(popupMenuWindow.dialogParent, {
                                            "widgetIndex": index,
                                            "widgetData": editor.initialValue,
                                            "settingsEditor": editor,
                                            "widgetId": widgetId,
                                            "sectionId": section,
                                            "screen": screen
                                          });

      if (dialog) {
        if (popupMenuWindow.showDialog(dialog, generation) === false) {
          editor.detach();
          dialog.destroy();
          return;
        }
        dialog.closed.connect(() => {
          editor.detach();
          dialog.destroy();
        });
        dialog.open();
      } else {
        editor.detach();
        Logger.e("BarService", "Failed to create widget settings dialog");
      }
    }

    if (component.status === Component.Ready) {
      instantiateAndOpen();
    } else if (component.status === Component.Error) {
      editor.detach();
      Logger.e("BarService", "Error loading widget settings dialog:", component.errorString());
    } else {
      component.statusChanged.connect(function () {
        if (component.status === Component.Ready) {
          instantiateAndOpen();
        } else if (component.status === Component.Error) {
          editor.detach();
          Logger.e("BarService", "Error loading widget settings dialog:", component.errorString());
        }
      });
    }
  }

  // Open plugin settings dialog
  // Parameters:
  //   screen: The screen to show the dialog on
  //   pluginManifest: The plugin's manifest object (must have entryPoints.settings)
  function openPluginSettings(screen, pluginManifest) {
    if (!pluginManifest || !pluginManifest.entryPoints || !pluginManifest.entryPoints.settings) {
      Logger.e("BarService", "Cannot open plugin settings: no settings entry point");
      return;
    }

    // Get the popup menu window to use as parent
    var popupMenuWindow = PanelService.getPopupMenuWindow(screen);
    if (!popupMenuWindow) {
      Logger.e("BarService", "No popup menu window found for screen");
      return;
    }

    return openPluginSettingsIn(popupMenuWindow, screen, pluginManifest);
  }

  function openPluginSettingsIn(popupMenuWindow, screen, pluginManifest, current = null, onPresented = null) {
    // Close any existing dialogs first to prevent stacking
    if (!closeExistingDialogs(popupMenuWindow))
      return false;
    var generation = popupMenuWindow.requestPresentation();

    var component = Qt.createComponent(Quickshell.shellDir + "/Widgets/NPluginSettingsPopup.qml");

    function instantiateAndOpen() {
      if (!popupMenuWindow || (current && !current()))
        return;
      var dialog = component.createObject(popupMenuWindow.dialogParent, {
                                            "showToastOnSave": true,
                                            "screen": screen
                                          });

      if (dialog) {
        if (popupMenuWindow.showDialog(dialog, generation) === false) {
          dialog.destroy();
          return;
        }
        dialog.presentationClosed.connect(() => dialog.destroy());
        if (onPresented) {
          // The host window is already visible, but the editor and its page
          // may still be loading. Only notify once the actual popup opens.
          function presented() {
            if (!dialog.opened)
              return;
            dialog.openedChanged.disconnect(presented);
            if (popupMenuWindow?.visible && popupMenuWindow.popupContentItem === dialog)
              onPresented();
          }
          dialog.openedChanged.connect(presented);
        }
        dialog.openPluginSettings(pluginManifest);
      } else {
        Logger.e("BarService", "Failed to create plugin settings dialog");
      }
    }

    if (component.status === Component.Ready) {
      instantiateAndOpen();
    } else if (component.status === Component.Error) {
      Logger.e("BarService", "Error loading plugin settings dialog:", component.errorString());
    } else {
      component.statusChanged.connect(function () {
        if (component.status === Component.Ready) {
          instantiateAndOpen();
        } else if (component.status === Component.Error) {
          Logger.e("BarService", "Error loading plugin settings dialog:", component.errorString());
        }
      });
    }
    return true;
  }
}
