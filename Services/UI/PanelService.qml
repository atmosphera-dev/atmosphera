pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/BarMonitors.js" as BarMonitors
import "../Plugins/PluginShellRequests.js" as Requests
import qs.Commons
import qs.Services.Compositor

Singleton {
  id: root

  // Preview/presentation only. This loader is never secure-lock evidence.
  property var lockScreen: null

  // Panels
  property var registeredPanels: ({})
  property var openedPanel: null
  property var closingPanel: null
  // Non-exclusive coexisting panel (e.g. persistent overlay maps). Tracked
  // separately from openedPanel so it doesn't participate in single-panel
  // mutual exclusion, but MainScreen can still render blur behind it.
  property var coexistingPanel: null
  property bool closedImmediately: false

  // Overlay launcher state (separate from normal panels)
  property bool overlayLauncherOpen: false
  property var overlayLauncherScreen: null
  property var overlayLauncherCore: null  // Reference to LauncherCore when overlay is active
  property var _overlayCores: new Map()
  property var _launcherLease: null
  // Brief window after panel opens where Exclusive keyboard is allowed on Hyprland
  // This allows text inputs to receive focus, then switches to OnDemand for click-to-close
  property bool isInitializingKeyboard: false

  // The key recording in progress, if any. Global shortcuts stay off while it lasts.
  property var _keyRecording: null
  readonly property bool isKeybindRecording: _keyRecording !== null

  // One recorder owns the keyboard at a time. Taking over tells the previous
  // owner, which may itself start another recording: check the returned receipt.
  function beginKeyRecording(onRetired) {
    const receipt = {
      onRetired: onRetired
    };
    const previous = _keyRecording;
    _keyRecording = receipt;
    if (previous)
      previous.onRetired();
    return receipt;
  }

  function isKeyRecordingCurrent(receipt) {
    return !!receipt && _keyRecording === receipt;
  }

  // Only the current owner can release; a stale receipt changes nothing.
  function endKeyRecording(receipt) {
    if (isKeyRecordingCurrent(receipt))
      _keyRecording = null;
  }

  signal willOpen
  signal didClose

  // Background slot assignments for dynamic panel background rendering
  // Slot 0: currently opening/open panel, Slot 1: closing panel,
  // Slot 2: non-exclusive coexisting panel (e.g. overlay map)
  property var backgroundSlotAssignments: [null, null, null]
  signal slotAssignmentChanged(int slotIndex, var panel)

  function assignToSlot(slotIndex, panel) {
    if (backgroundSlotAssignments[slotIndex] !== panel) {
      var newAssignments = backgroundSlotAssignments.slice();
      newAssignments[slotIndex] = panel;
      backgroundSlotAssignments = newAssignments;
      slotAssignmentChanged(slotIndex, panel);
    }
  }

  // Popup menu windows (one per screen) - used for both tray menus and context menus
  // No prototype, so an output's name can only find a registered window.
  property var popupMenuWindows: Object.create(null)
  signal popupMenuWindowRegistered(var screen)

  // Register this panel (called after panel is loaded) until it is torn down
  function registerPanel(panel) {
    const name = panel.objectName;
    registeredPanels[name] = panel;
    panel.Component.destruction.connect(() => root.unregisterPanel(name, panel));
    Logger.d("PanelService", "Registered panel:", name);
  }

  // A panel that has already been replaced leaves its replacement registered.
  function unregisterPanel(name, panel) {
    if (registeredPanels[name] === panel)
      delete registeredPanels[name];
    if (_launcherLease?.panel === panel)
      _launcherLease = null;
    closedPanel(panel);
  }

  // Register popup menu window for a screen
  function registerPopupMenuWindow(screen, window) {
    if (!screen || !window)
      return;
    var key = screen.name;
    popupMenuWindows = Object.assign(Object.create(null), popupMenuWindows, {
                                       [key]: window
                                     });
    Logger.d("PanelService", "Registered popup menu window for screen:", key);
    popupMenuWindowRegistered(screen);
  }

  // Unregister popup menu window for a screen (called on destruction). A window
  // that has already been replaced leaves its replacement registered.
  function unregisterPopupMenuWindow(screen, window) {
    if (!screen || popupMenuWindows[screen.name] !== window)
      return;
    var key = screen.name;
    const remaining = Object.assign(Object.create(null), popupMenuWindows);
    delete remaining[key];
    popupMenuWindows = remaining;
    Logger.d("PanelService", "Unregistered popup menu window for screen:", key);
  }

  // Get popup menu window for a screen
  function getPopupMenuWindow(screen) {
    const popup = getPluginPopupMenuWindow(screen);
    return popup?.legacyAvailable === false ? null : popup;
  }

  function getPluginPopupMenuWindow(screen) {
    if (!screen)
      return null;
    return popupMenuWindows[screen.name] || null;
  }

  // Show a context menu with proper handling for all compositors
  // Optional targetItem: if provided, menu will be horizontally centered on this item instead of anchorItem
  function showContextMenu(contextMenu, anchorItem, screen, targetItem) {
    if (!contextMenu || !anchorItem)
      return;

    var popupMenuWindow = getPopupMenuWindow(screen);
    if (popupMenuWindow && popupMenuWindow.showContextMenu(contextMenu)) {
      contextMenu.openAtItem(anchorItem, screen, targetItem);
      return true;
    }
    return false;
  }

  // Close any open context menu or popup menu window
  function closeContextMenu(screen) {
    var popupMenuWindow = getPopupMenuWindow(screen);
    if (popupMenuWindow) {
      return popupMenuWindow.close();
    }
    return true;
  }

  // Show a tray menu with proper handling for all compositors
  // Returns true if menu was shown successfully
  function showTrayMenu(screen, trayItem, trayMenu, anchorItem, menuX, menuY, widgetSection, widgetIndex) {
    if (!trayItem || !trayMenu || !anchorItem)
      return false;

    var popupMenuWindow = getPopupMenuWindow(screen);
    if (popupMenuWindow && popupMenuWindow.showContextMenu(trayMenu)) {
      trayMenu.trayItem = trayItem;
      trayMenu.widgetSection = widgetSection;
      trayMenu.widgetIndex = widgetIndex;
      trayMenu.showAt(anchorItem, menuX, menuY);
    } else {
      return false;
    }
    return true;
  }

  // Close tray menu
  function closeTrayMenu(screen) {
    var popupMenuWindow = getPopupMenuWindow(screen);
    if (popupMenuWindow) {
      // This closes both the window and calls hideMenu on the tray menu
      popupMenuWindow.close();
    }
  }

  // Find a fallback screen, prioritizing 0x0 position (primary)
  function findFallbackScreen() {
    let primaryCandidate = null;
    let firstScreen = null;

    for (let i = 0; i < Quickshell.screens.length; i++) {
      const s = Quickshell.screens[i];
      if (s.x === 0 && s.y === 0) {
        primaryCandidate = s;
      }
      if (!firstScreen) {
        firstScreen = s;
      }
    }

    return primaryCandidate || firstScreen || null;
  }

  // Returns a panel (loads it on-demand if not yet loaded)
  // By default, if panel not found on screen, tries other screens (favoring 0x0)
  // Pass fallback=false to disable this behavior
  function getPanel(name, screen, fallback = true) {
    if (!screen) {
      Logger.d("PanelService", "missing screen for getPanel:", name);
      // If no screen specified, return the first matching panel
      for (var key in registeredPanels) {
        if (key.startsWith(name + "-") && usablePanel(key)) {
          return registeredPanels[key];
        }
      }
      return null;
    }

    var panelKey = `${name}-${screen.name}`;

    // Check if panel is already loaded
    if (usablePanel(panelKey)) {
      return registeredPanels[panelKey];
    }

    // If fallback enabled, try to find panel on another screen
    if (fallback) {
      // First try the primary screen (0x0)
      var fallbackScreen = findFallbackScreen();
      if (fallbackScreen && fallbackScreen.name !== screen.name) {
        var fallbackKey = `${name}-${fallbackScreen.name}`;
        if (usablePanel(fallbackKey)) {
          Logger.d("PanelService", "Panel fallback from", screen.name, "to", fallbackScreen.name);
          return registeredPanels[fallbackKey];
        }
      }

      // Try any other screen
      for (var key in registeredPanels) {
        if (key.startsWith(name + "-") && usablePanel(key)) {
          Logger.d("PanelService", "Panel fallback to first available:", key);
          return registeredPanels[key];
        }
      }
    }

    Logger.w("PanelService", "Panel not found:", panelKey);
    return null;
  }

  // Check if a panel exists
  function hasPanel(name) {
    return name in registeredPanels;
  }

  // Check if panels can be shown on a given screen (has a bar, allowPanelsOnScreenWithoutBar, or no screen has a bar)
  function canShowPanelsOnScreen(screen) {
    const name = screen?.name || "";
    return BarMonitors.allowsPanels(Settings.data.bar.monitors, name, Quickshell.screens.map(s => s.name), Settings.data.general.allowPanelsOnScreenWithoutBar);
  }

  // Panels from their opening until they have finished closing, also when another one
  // has taken their slot by then.
  property var _unfinishedPanels: []
  // The screens of these. One leaves on a later turn: until then the panel is still
  // telling others that it closed.
  property var _panelScreens: []

  function _trackPanel(panel, unfinished) {
    if (_unfinishedPanels.includes(panel) === unfinished)
      return;
    _unfinishedPanels = unfinished ? _unfinishedPanels.concat([panel]) : _unfinishedPanels.filter(other => other !== panel);
    if (unfinished && !_panelScreens.includes(panel.screen))
      _panelScreens = _panelScreens.concat([panel.screen]);
    Qt.callLater(root._settlePanelScreens);
  }

  function _settlePanelScreens() {
    const current = _unfinishedPanels.map(panel => panel.screen);
    if (_panelScreens.some(screen => !current.includes(screen)))
      _panelScreens = _panelScreens.filter(screen => current.includes(screen));
  }

  // Whether a screen has its panels: where they can be shown, and where one is still
  // open, as it can hold unsaved edits.
  function keepsPanels(screen): bool {
    return canShowPanelsOnScreen(screen) || _panelScreens.includes(screen);
  }

  // A screen that only keeps its panels for the open one doesn't open another.
  function usablePanel(key): bool {
    const panel = registeredPanels[key];
    return !!panel && (canShowPanelsOnScreen(panel.screen) || _unfinishedPanels.includes(panel));
  }

  // Find a screen that can show panels
  function findScreenForPanels() {
    for (let i = 0; i < Quickshell.screens.length; i++) {
      if (canShowPanelsOnScreen(Quickshell.screens[i])) {
        return Quickshell.screens[i];
      }
    }
    return null;
  }

  // Timer to switch from Exclusive to OnDemand keyboard focus on Hyprland
  Timer {
    id: keyboardInitTimer
    interval: 100
    repeat: false
    onTriggered: {
      root.isInitializingKeyboard = false;
    }
  }

  function admitPanelOpen(panel): bool {
    // Refusal must happen before context menus, focus or presentation slots
    // change. A replacement cannot cover a retained dirty Settings page.
    if (panel.exclusiveOpen !== false && openedPanel && openedPanel !== panel && openedPanel.canClose && !openedPanel.canClose())
      return false;
    // The per-screen boundary arbitrates pending popup leases as well as
    // already-visible menus. Later intentional panel-item menus remain valid.
    // A desktop widget's popup is asked too, where bar menus are not available.
    return closeShellRequestPopup(panel.screen);
  }

  // Helper to keep only one panel open at any time
  function willOpenPanel(panel, alreadyAdmitted = false) {
    if (!alreadyAdmitted && !admitPanelOpen(panel))
      return false;
    _trackPanel(panel, true);
    if (panel.exclusiveOpen === false) {
      coexistingPanel = panel;
      assignToSlot(2, panel);
      return;
    }
    if (closingPanel === panel) {
      closingPanel = null;
      assignToSlot(1, null);
    }
    // Close overlay launcher if open
    if (overlayLauncherOpen) {
      overlayLauncherOpen = false;
      overlayLauncherScreen = null;
    }

    if (openedPanel && openedPanel !== panel) {
      // Move current panel to closing slot before closing it
      closingPanel = openedPanel;
      assignToSlot(1, closingPanel);
      openedPanel.close();
    }

    // Assign new panel to open slot
    openedPanel = panel;
    assignToSlot(0, panel);

    // Start keyboard initialization period (for Hyprland workaround)
    if (panel && panel.exclusiveKeyboard) {
      isInitializingKeyboard = true;
      keyboardInitTimer.restart();
    }

    // emit signal
    willOpen();
  }

  function shellRequestOutputEligible(screen): bool {
    return !!screen && Quickshell.screens.includes(screen) && canShowPanelsOnScreen(screen);
  }

  function exactPanel(name, screen): var {
    const panel = name && screen ? registeredPanels[`${name}-${screen.name}`] : null;
    return panel?.screen === screen ? panel : null;
  }

  function shellRequestPopup(screen): var {
    const popup = getPluginPopupMenuWindow(screen);
    return popup?.screen === screen ? popup : null;
  }

  function closeShellRequestPopup(screen): bool {
    return shellRequestPopup(screen)?.close() !== false;
  }

  // Also on a screen that only keeps this panel: it can't open there, but it can close.
  function isShellPanelOpen(screen, destination): bool {
    const panel = exactPanel(Requests.panelName(destination), screen);
    return !!panel?.isPanelOpen && !panel.isClosing;
  }

  function nativeHoverPanelOpen(name, screen): bool {
    // Preserve the pre-existing native bar lookup policy. Never exposed to plugins.
    return !!getPanel(name, screen)?.isPanelOpen;
  }

  function requestShellPanel(screen, destination, action, anchor): bool {
    const request = Requests.panelRequest(destination, {
                                            action
                                          });
    const panel = exactPanel(Requests.panelName(destination), screen);
    if (!request || !panel)
      return false;
    const open = isShellPanelOpen(screen, destination);
    if (action === "close" || (action === "toggle" && open))
      return open && panel.close() !== false;
    return open || (shellRequestOutputEligible(screen) && panel.openForShellRequest(anchor));
  }

  function registerOverlayCore(screen, core): void {
    _overlayCores.set(screen, core);
    overlayLauncherCore = core;
    Qt.callLater(root.applyLauncherRequestSeed);
  }

  function unregisterOverlayCore(screen, core): void {
    if (_overlayCores.get(screen) === core)
      _overlayCores.delete(screen);
    if (overlayLauncherCore === core)
      overlayLauncherCore = null;
  }

  function launcherRequestOpen(screen, overlay, panel): bool {
    return overlay ? overlayLauncherOpen && overlayLauncherScreen === screen : !!panel?.keyboardActive;
  }

  function launcherOpenOn(screen): bool {
    return launcherRequestOpen(screen, Settings.data.appLauncher.overviewLayer, exactPanel("launcherPanel", screen));
  }

  function launcherRequestCore(screen, overlay, panel): var {
    return overlay ? _overlayCores.get(screen) : panel?.launcherCoreRef;
  }

  function applyLauncherRequestSeed(): void {
    const lease = _launcherLease;
    const seed = lease?.seed;
    if (!seed || !lease.open() || !seed.current() || !shellRequestOutputEligible(lease.screen) || lease.overlay !== Settings.data.appLauncher.overviewLayer)
      return;
    const core = launcherRequestCore(lease.screen, lease.overlay, lease.panel);
    if (!core?.isOpen || core.screen !== lease.screen)
      return;
    // Clear before the write: provider code can submit another request.
    lease.seed = null;
    core.setSearchText(seed.query);
  }

  function deliverLauncherClosed(screen, observers): void {
    if (!Quickshell.screens.includes(screen))
      return;
    for (const observer of observers) {
      if (!observer.current())
        continue;
      try {
        observer.callback();
      } catch (error) {
        Logger.w("PanelService", "Launcher close observer failed:", error);
      }
    }
  }

  function watchLauncherRequest(screen, overlay, panel): var {
    const lease = {
      screen,
      overlay,
      panel,
      observers: [],
      seed: null,
      settled: false,
      closing: false,
      open: isOpen
    };
    function isOpen() {
      return root.launcherRequestOpen(screen, overlay, panel);
    }
    function finish(closed) {
      if (lease.settled)
        return;
      lease.settled = true;
      if (root._launcherLease === lease)
        root._launcherLease = null;
      if (overlay) {
        root.overlayLauncherOpenChanged.disconnect(overlayChanged);
        root.overlayLauncherScreenChanged.disconnect(overlayChanged);
      } else if (panel) {
        panel.closed.disconnect(panelClosed);
        panel.keyboardActiveChanged.disconnect(panelChanged);
      }
      if (closed && lease.observers.length)
        Qt.callLater(() => root.deliverLauncherClosed(screen, lease.observers));
    }
    function panelClosed() {
      finish(true);
    }
    function panelChanged() {
      if (!isOpen())
        lease.closing = true;
      else if (lease.closing)
        finish(false); // A cancelled close is not a completed dismissal.
    }
    function overlayChanged() {
      if (!isOpen())
        finish(true);
    }
    if (overlay) {
      root.overlayLauncherOpenChanged.connect(overlayChanged);
      root.overlayLauncherScreenChanged.connect(overlayChanged);
    } else {
      panel.keyboardActiveChanged.connect(panelChanged);
      panel.closed.connect(panelClosed);
    }
    return lease;
  }

  function openRequestedLauncher(screen, overlay, panel): bool {
    if (!overlay)
      return !!panel?.openForShellRequest(null);
    if (openedPanel?.canClose && !openedPanel.canClose())
      return false;
    if (!closeShellRequestPopup(screen))
      return false;
    showOverlayLauncher(screen);
    return launcherRequestOpen(screen, true, null);
  }

  function requestLauncher(screen, request, onClosed, current): bool {
    if (!current())
      return false;
    const overlay = Settings.data.appLauncher.overviewLayer;
    const panel = overlay ? null : exactPanel("launcherPanel", screen);
    const open = launcherRequestOpen(screen, overlay, panel);
    let lease = _launcherLease;
    if (lease?.screen !== screen || lease.overlay !== overlay || lease.panel !== panel || !lease.open())
      lease = null;
    const core = launcherRequestCore(screen, overlay, panel);
    const query = (lease?.seed?.current() ? lease.seed.query : undefined) ?? core?.searchText ?? "";
    const transition = Requests.launcherTransition(request, open, query);
    if (transition === "refuse")
      return false;
    if (transition === "close") {
      // The callbacks already attached to this launch are the only receipts.
      if (overlay) {
        closeOverlayLauncher();
        return true;
      }
      return panel.close() !== false;
    }
    // A screen that only keeps the launcher until it closes takes no other request.
    if (!shellRequestOutputEligible(screen))
      return false;
    if (transition === "open" && !openRequestedLauncher(screen, overlay, panel))
      return false;
    if (!current() || !launcherRequestOpen(screen, overlay, panel))
      return false;
    if (!lease) {
      lease = watchLauncherRequest(screen, overlay, panel);
      _launcherLease = lease;
    }
    if (onClosed)
      lease.observers.push({
                             callback: onClosed,
                             current
                           });
    if (request.query !== undefined)
      lease.seed = {
        query: request.query,
        current
      };
    applyLauncherRequestSeed();
    return true;
  }

  function capturePanel(screen): var {
    return openedPanel?.screen === screen ? openedPanel : null;
  }

  function captureSettingsWindow(screen): var {
    const window = SettingsPanelService.settingsWindow;
    return window?.visible && window.screen === screen ? window : null;
  }

  function captureClosingPanels(screen): var {
    return Object.values(registeredPanels).filter(panel => panel?.screen === screen && panel.isClosing);
  }

  function captureReady(screen): bool {
    return Quickshell.screens.includes(screen) && !capturePanel(screen) && !captureSettingsWindow(screen) && !launcherRequestOpen(screen, true, null) && !shellRequestPopup(screen)?.visible && !captureClosingPanels(screen).length;
  }

  function completeCapture(screen, callback, current, closed): void {
    if (current())
      callback(closed && captureReady(screen));
  }

  function waitForCaptureClose(screen, panels, callback, current): void {
    const waiting = new Set(panels);
    const disconnect = [];
    let settled = false;
    function finish(closed) {
      if (settled)
        return;
      settled = true;
      for (const release of disconnect)
        release();
      Qt.callLater(() => root.completeCapture(screen, callback, current, closed));
    }
    function replaced() {
      if (root.capturePanel(screen) || root.launcherRequestOpen(screen, true, null))
        finish(false);
    }
    function outputChanged() {
      if (!Quickshell.screens.includes(screen))
        finish(false);
    }
    if (!waiting.size) {
      finish(true);
      return;
    }
    for (const panel of panels) {
      function closed() {
        waiting.delete(panel);
        if (!waiting.size)
          finish(true);
      }
      panel.closed.connect(closed);
      disconnect.push(() => panel?.closed.disconnect(closed));
    }
    root.willOpen.connect(replaced);
    disconnect.push(() => root.willOpen.disconnect(replaced));
    Quickshell.screensChanged.connect(outputChanged);
    disconnect.push(() => Quickshell.screensChanged.disconnect(outputChanged));
  }

  function prepareCapture(screen, callback, current): bool {
    if (!current() || !screen || !Quickshell.screens.includes(screen))
      return false;
    const panel = capturePanel(screen);
    const settings = captureSettingsWindow(screen);
    if (panel && !panel.isClosing && !panel.canClose())
      return false;
    if (settings && SettingsPanelService.closeWindow() === false)
      return false;
    if (!closeShellRequestPopup(screen))
      return false;
    if (launcherRequestOpen(screen, true, null))
      closeOverlayLauncher();
    if (panel && !panel.isClosing && panel.close() === false)
      return false;
    waitForCaptureClose(screen, captureClosingPanels(screen), callback, current);
    return true;
  }

  // Open launcher panel (handles both normal and overlay mode)
  function openLauncher(screen) {
    if (Settings.data.appLauncher.overviewLayer) {
      if (openedPanel && openedPanel.canClose && !openedPanel.canClose())
        return false;
      if (closeContextMenu(screen) === false)
        return false;
      showOverlayLauncher(screen);
    } else {
      // Normal mode - use the SmartPanel
      var panel = getPanel("launcherPanel", screen);
      if (panel)
        panel.open();
    }
  }

  function showOverlayLauncher(screen): void {
    // Close any regular panel first.
    if (openedPanel) {
      closingPanel = openedPanel;
      assignToSlot(1, closingPanel);
      openedPanel.close();
      openedPanel = null;
    }
    overlayLauncherOpen = true;
    overlayLauncherScreen = screen;
    willOpen();
  }

  // Toggle launcher panel
  function toggleLauncher(screen) {
    if (Settings.data.appLauncher.overviewLayer) {
      if (overlayLauncherOpen && overlayLauncherScreen === screen) {
        closeOverlayLauncher();
      } else {
        openLauncher(screen);
      }
    } else {
      var panel = getPanel("launcherPanel", screen);
      if (panel)
        panel.toggle();
    }
  }

  // Close overlay launcher
  function closeOverlayLauncher() {
    if (overlayLauncherOpen) {
      overlayLauncherOpen = false;
      overlayLauncherScreen = null;
      didClose();
    }
  }

  // Close overlay launcher immediately (for app launches)
  function closeOverlayLauncherImmediately() {
    if (overlayLauncherOpen) {
      closedImmediately = true;
      overlayLauncherOpen = false;
      overlayLauncherScreen = null;
      didClose();
    }
  }

  // ==================== Unified Launcher API ====================
  // These methods work for both normal (SmartPanel) and overlay modes

  function isLauncherOpen(screen) {
    if (Settings.data.appLauncher.overviewLayer) {
      return overlayLauncherOpen && overlayLauncherScreen === screen;
    } else {
      var panel = getPanel("launcherPanel", screen);
      return panel ? panel.isPanelOpen : false;
    }
  }

  function getLauncherSearchText(screen) {
    if (Settings.data.appLauncher.overviewLayer) {
      return overlayLauncherCore ? overlayLauncherCore.searchText : "";
    } else {
      var panel = getPanel("launcherPanel", screen);
      return panel ? panel.searchText : "";
    }
  }

  function setLauncherSearchText(screen, text) {
    if (Settings.data.appLauncher.overviewLayer) {
      if (overlayLauncherCore)
        overlayLauncherCore.setSearchText(text);
    } else {
      var panel = getPanel("launcherPanel", screen);
      if (panel)
        panel.setSearchText(text);
    }
  }

  function openLauncherWithSearch(screen, searchText) {
    if (Settings.data.appLauncher.overviewLayer) {
      openLauncher(screen);
      // Set search text after core is ready
      Qt.callLater(() => {
        if (overlayLauncherCore)
          overlayLauncherCore.setSearchText(searchText);
      });
    } else {
      var panel = getPanel("launcherPanel", screen);
      if (panel) {
        panel.open();
        panel.setSearchText(searchText);
      }
    }
  }

  function closeLauncher(screen) {
    if (Settings.data.appLauncher.overviewLayer) {
      closeOverlayLauncher();
    } else {
      var panel = getPanel("launcherPanel", screen);
      if (panel)
        panel.close();
    }
  }

  // Close any open panel (for general use)
  function closePanel() {
    if (overlayLauncherOpen) {
      closeOverlayLauncher();
    } else if (openedPanel && openedPanel.close) {
      openedPanel.close();
    }
  }

  function closedPanel(panel) {
    _trackPanel(panel, false);
    // Content destruction can reset a plugin's behavior declarations before
    // close completes. Release by registered identity, never current flags.
    const wasExclusive = openedPanel === panel || closingPanel === panel;
    if (coexistingPanel === panel) {
      coexistingPanel = null;
      assignToSlot(2, null);
    }

    if (openedPanel && openedPanel === panel) {
      openedPanel = null;
      assignToSlot(0, null);
    }

    if (closingPanel && closingPanel === panel) {
      closingPanel = null;
      assignToSlot(1, null);
    }

    // Closing an overlay must not disturb the ordinary panel's keyboard lease.
    if (!wasExclusive)
      return;

    // Reset keyboard init state
    isInitializingKeyboard = false;
    keyboardInitTimer.stop();

    // emit signal
    didClose();
  }

  // Close panels when compositor overview opens (if setting is enabled)
  Connections {
    target: CompositorService
    enabled: Settings.data.bar.hideOnOverview

    function onOverviewActiveChanged() {
      if (CompositorService.overviewActive && root.openedPanel) {
        root.openedPanel.close();
      }
    }
  }
}
