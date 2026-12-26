import QtQuick
import Quickshell
import Quickshell.Wayland
import "../../Helpers/BarMonitors.js" as BarMonitors
import qs.Commons
import qs.Services.Compositor

/**
* Detects which screen the cursor is currently on by creating a temporary
* invisible PanelWindow. Use withCurrentScreen() to get the screen asynchronously.
*
* Usage:
*   CurrentScreenDetector {
*     id: screenDetector
*   }
*
*   function doSomething() {
*     screenDetector.withCurrentScreen(function(screen) {
*       // screen is the ShellScreen where cursor is
*     })
*   }
*
* The callback always receives a screen. When none is connected the request ends
* without calling it; pass a third argument to be told.
*/
Item {
  id: root

  // The one request waiting for a screen: {callback, skipBarCheck, failed}
  property var pendingRequest: null

  // Detected screen
  property var detectedScreen: null

  // Signal emitted when screen is detected from the PanelWindow
  signal screenDetected(var detectedScreen)

  onScreenDetected: function (detectedScreen) {
    // A closing detection window must not answer the next request.
    if (!root.pendingRequest)
      return;
    root.detectedScreen = detectedScreen;
    screenDetectorDebounce.restart();
  }

  /**
  * Find a fallback screen that has a bar configured.
  * Prioritizes the screen at position 0x0 (likely the primary screen).
  */
  function findScreenWithBar(): var {
    let primaryCandidate = null;
    let firstWithBar = null;

    for (let i = 0; i < Quickshell.screens.length; i++) {
      const s = Quickshell.screens[i];
      const hasBar = BarMonitors.includes(Settings.data.bar.monitors, s.name);

      if (hasBar) {
        // Check if this is at 0x0 (primary position)
        if (s.x === 0 && s.y === 0) {
          primaryCandidate = s;
        }
        // Track first screen with bar as fallback
        if (!firstWithBar) {
          firstWithBar = s;
        }
      }
    }

    // Prefer primary (0x0), then first with bar, then just first screen
    return primaryCandidate || firstWithBar || Quickshell.screens[0] || null;
  }

  /**
  * The connected screen a request should use, or null when there is none.
  * If panels are not allowed on a screen without a bar, use one that has it.
  */
  function resolveScreen(screen: var, skipBarCheck: bool): var {
    const connected = Quickshell.screens.find(s => s.name === screen?.name);
    if (!connected)
      return findScreenWithBar();
    if (skipBarCheck)
      return connected;
    const names = Quickshell.screens.map(s => s.name);
    return BarMonitors.allowsPanels(Settings.data.bar.monitors, connected.name, names, Settings.data.general.allowPanelsOnScreenWithoutBar) ? connected : findScreenWithBar();
  }

  /**
  * End the pending request with a screen, or as failed without one.
  * The request is cleared first, so the next one is accepted whatever happens.
  */
  function settleRequest(screen: var) {
    const request = root.pendingRequest;
    root.pendingRequest = null;
    root.detectedScreen = null;
    screenDetectorDebounce.stop();
    screenDetectorLoader.active = false;
    if (!request)
      return;
    try {
      deliver(request, screen);
    } catch (e) {
      Logger.e("CurrentScreenDetector", "Callback failed:", e);
    }
  }

  function deliver(request: var, screen: var) {
    if (screen) {
      Logger.d("CurrentScreenDetector", "Executing callback on screen:", screen.name);
      request.callback(screen);
      return;
    }
    Logger.w("CurrentScreenDetector", "No screen is connected, request failed");
    request.failed?.();
  }

  /**
  * Execute callback with the screen where the cursor currently is.
  * On single-monitor setups, executes immediately.
  * On multi-monitor setups, briefly opens an invisible window to detect the screen.
  * Without any screen, executes failed instead, if given.
  */
  function withCurrentScreen(callback: var, skipBarCheck: bool, failed: var) {
    if (root.pendingRequest) {
      Logger.w("CurrentScreenDetector", "Another detection is pending, ignoring new call");
      return;
    }

    const request = {
      "callback": callback,
      "skipBarCheck": !!skipBarCheck,
      "failed": failed
    };

    // Without a choice of screens there is nothing to detect
    if (Quickshell.screens.length <= 1) {
      deliver(request, Quickshell.screens[0]);
      return;
    }

    // Try compositor-specific focused monitor detection first
    const focused = CompositorService.getFocusedScreen();
    if (focused) {
      deliver(request, resolveScreen(focused, request.skipBarCheck));
      return;
    }

    // Fallback: Multi-monitor setup needs async detection via invisible PanelWindow
    root.detectedScreen = null;
    root.pendingRequest = request;
    screenDetectorLoader.active = true;
  }

  // The detection window may report nothing when its screen goes away.
  Connections {
    target: Quickshell
    function onScreensChanged() {
      if (!root.pendingRequest)
        return;
      if (Quickshell.screens.length === 0)
        root.settleRequest(null);
      else
        screenDetectorDebounce.restart();
    }
  }

  Timer {
    id: screenDetectorDebounce
    running: false
    interval: 40
    onTriggered: {
      Logger.d("CurrentScreenDetector", "Screen debounced to:", root.detectedScreen?.name || "null");
      root.settleRequest(root.resolveScreen(root.detectedScreen, root.pendingRequest?.skipBarCheck ?? false));
    }
  }

  // Invisible dummy PanelWindow to detect which screen should receive the action
  Loader {
    id: screenDetectorLoader
    active: false

    sourceComponent: PanelWindow {
      implicitWidth: 0
      implicitHeight: 0
      color: "transparent"
      WlrLayershell.exclusionMode: ExclusionMode.Ignore
      WlrLayershell.namespace: "atmosphera-screen-detector"
      mask: Region {}

      onScreenChanged: root.screenDetected(screen)
    }
  }
}
