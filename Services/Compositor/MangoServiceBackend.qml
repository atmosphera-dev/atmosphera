import Mango
import QtQuick
import "../../Helpers/MangoWindow.js" as MangoWindow
import "../../Helpers/ShellText.js" as ShellText
import qs.Commons

// mangoqml-backed IPC backend for MangoService.
// Loaded via Loader so systems without qt6-mangowcqml installed degrade
// gracefully (empty workspaces, no windows) instead of failing to load.
Item {
  id: backend

  // ===== BACKEND INTERFACE =====

  // Workspace data (tags from mangowc)
  property ListModel workspaces: ListModel {}
  // Window data (clients from mangowc)
  property var windows: []
  // Focused window id, or null (see CompositorService)
  property var focusedWindowId: null
  // Active monitor name
  property string selectedMonitor: ""
  // Current layout symbol on the active monitor
  property string currentLayoutSymbol: ""

  // ===== SIGNALS =====

  signal workspaceChanged
  signal activeWindowChanged
  signal windowListChanged
  signal displayScalesChanged

  // ===== INITIALIZATION =====

  Component.onCompleted: {
    Logger.i("MangoService", "Initializing mangoqml backend (mmsg IPC)");
    internal._init();
  }

  // Subscribe to watch streams when the connection state changes
  Connections {
    target: MangoConnection
    function onConnectionStateChanged() {
      if (MangoConnection.isConnected) {
        MangoEvents.subscribeWatchStreams();
      }
    }
  }

  // ===== INTERNAL STATE =====

  QtObject {
    id: internal

    // Screen name → output mapping for multi-monitor support
    property var outputMap: ({})
    // Stable output indices (for workspace ID generation)
    property var outputIndices: ({})
    property int outputCounter: 0
    // Window ID -> last shown {output, tag}, for clients that report neither
    property var windowPlacements: ({})
    // Client -> stable ID mapping
    property var toplevelIdMap: ({})
    property int windowIdCounter: 0

    // Initialize the backend
    function _init() {
      // Connect to mango events
      MangoEvents.clientsChanged.connect(internal.onClientsChanged);
      MangoEvents.monitorsChanged.connect(internal.onMonitorsChanged);
      MangoEvents.tagsChanged.connect(internal.onTagsChanged);
      MangoEvents.focusingClientChanged.connect(internal.onFocusingClientChanged);

      // Subscribe to watch streams when connection is ready
      if (MangoConnection.isConnected) {
        MangoEvents.subscribeWatchStreams();
      }

      // Bootstrap from cached snapshots
      internal.onClientsChanged(MangoEvents.lastClientsSnapshot());
      internal.onMonitorsChanged(MangoEvents.lastMonitorsSnapshot());
      internal.onTagsChanged(MangoEvents.lastTagsSnapshot());
      internal.onFocusingClientChanged(MangoEvents.lastFocusingClientSnapshot());
    }

    // ===== EVENT HANDLERS =====

    function onClientsChanged(clients) {
      internal.rebuildWindows(clients);
    }

    function onMonitorsChanged(monitors) {
      internal.rebuildOutputs(monitors);
      internal.rebuildWorkspaces();
    }

    function onTagsChanged(tags) {
      internal.rebuildTags(tags);
      internal.rebuildWorkspaces();
    }

    function onFocusingClientChanged(client) {
      internal.updateFocus(client);
    }

    // ===== OUTPUT/WORKSPACE MANAGEMENT =====

    function rebuildOutputs(monitors) {
      internal.outputMap = {};
      for (var i = 0; i < monitors.length; i++) {
        const m = monitors[i];
        const name = m.name;
        internal.outputMap[name] = m;

        if (m.active) {
          backend.selectedMonitor = name;
          backend.currentLayoutSymbol = m.layout_symbol || "";
        }
      }
    }

    function getOutputIndex(outputName) {
      if (!(outputName in internal.outputIndices)) {
        internal.outputIndices[outputName] = internal.outputCounter++;
      }
      return internal.outputIndices[outputName];
    }

    function rebuildWorkspaces() {
      const ws = [];
      const monitors = Object.values(internal.outputMap);

      for (const monitor of monitors) {
        const outputName = monitor.name;
        const outputIdx = internal.getOutputIndex(outputName);
        const tags = monitor.tags || [];

        for (const tag of tags) {
          const tagId = tag.index; // mangowc tag indices are 1-based
          const uniqueId = outputIdx * 100 + tagId;

          ws.push({
                    id: uniqueId,
                    routeId: tagId,
                    idx: tagId,
                    name: tagId.toString(),
                    output: outputName,
                    isActive: tag.is_active,
                    isFocused: tag.is_active && monitor.active,
                    isUrgent: tag.is_urgent,
                    isOccupied: (tag.client_count || 0) > 0
                  });
        }
      }

      ws.sort((a, b) => a.id - b.id);

      backend.workspaces.clear();
      for (const w of ws) {
        backend.workspaces.append(w);
      }

      backend.workspaceChanged();
    }

    function rebuildTags(tags) {
      // Tags come from the all-tags watch stream — flatten per-monitor
      // into a unified tag list with output association
      // (This is handled by rebuildWorkspaces which uses monitor.tags)
    }

    function dispatchToMonitors(command) {
      for (const name of Object.keys(internal.outputMap))
        MangoActions.dispatch(command, [MangoWindow.monitorPattern(name)]);
    }

    // ===== WINDOW MANAGEMENT =====

    function rebuildWindows(clients) {
      const windows = [];
      let focused = null;

      for (let i = 0; i < clients.length; i++) {
        const client = clients[i];
        const windowId = internal.getWindowId(client);
        const placement = MangoWindow.placement(client, internal.outputMap, internal.windowPlacements[windowId]);
        internal.windowPlacements[windowId] = placement;
        const outputName = placement.output || backend.selectedMonitor || "DP-1";
        const tagId = placement.tag;

        if (tagId === null)
          // Skip windows with no known tag

          continue;
        const outputIdx = internal.getOutputIndex(outputName);
        const workspaceId = outputIdx * 100 + tagId;

        const record = {
          id: windowId,
          idx: i,
          appId: client.appid || "",
          title: client.title || "",
          output: outputName,
          workspaceId: workspaceId,
          isFloating: client.is_floating,
          isFullscreen: client.is_fullscreen,
          isUrgent: client.is_urgent,
          isScratchpad: client.is_scratchpad,
          handle: client // keep reference for activate/close
        };

        windows.push(record);

        if (client.is_focused) {
          focused = windowId;
        }
      }

      // Forget closed windows: mangowc may give their id to a new one
      internal.toplevelIdMap = MangoWindow.retained(internal.toplevelIdMap, Array.from(clients, client => client.id));
      internal.windowPlacements = MangoWindow.retained(internal.windowPlacements, Object.values(internal.toplevelIdMap));

      // Rows and focus first, then notify (CompositorService contract)
      const focusChanged = focused !== backend.focusedWindowId;
      backend.windows = windows;
      backend.focusedWindowId = focused;
      backend.windowListChanged();
      if (focusChanged)
        backend.activeWindowChanged();
    }

    function getWindowId(client) {
      const key = client.id;
      if (!(key in internal.toplevelIdMap)) {
        internal.toplevelIdMap[key] = ++internal.windowIdCounter;
      }
      return internal.toplevelIdMap[key];
    }

    function updateFocus(client) {
      // An empty focusing_client payload means nothing is focused
      const known = client && client.id !== undefined && client.id !== null;
      internal.setFocus(known ? internal.getWindowId(client) : null);
    }

    function setFocus(windowId) {
      if (windowId !== backend.focusedWindowId) {
        backend.focusedWindowId = windowId;
        backend.activeWindowChanged();
      }
    }
  }

  // ===== PUBLIC API =====

  function initialize() {
    // Initialization is handled by Component.onCompleted
  }

  function switchToWorkspace(workspace) {
    // Takes the tag's number and focuses its output, like a click on it
    MangoActions.dispatch("viewcrossmon", [workspace.idx.toString(), MangoWindow.monitorPattern(workspace.output)]);
  }

  function focusWindow(window) {
    if (window.handle && window.handle.id) {
      MangoActions.focusWindow(window.handle.id);
    }
  }

  function closeWindow(window) {
    if (window.handle && window.handle.id) {
      MangoActions.closeWindow(window.handle.id);
    }
  }

  // Power only: a disabled output leaves the layout and its windows move.
  function turnOffMonitors() {
    internal.dispatchToMonitors("sleep_monitor");
  }

  function turnOnMonitors() {
    internal.dispatchToMonitors("wakeup_monitor");
  }

  function logout() {
    MangoActions.dispatch("quit", []);
  }

  function spawn(command) {
    MangoActions.dispatch("spawn_shell", [ShellText.fromArgv(command)]);
  }

  function cycleKeyboardLayout() {
    Logger.w("MangoService", "Keyboard layout cycling not supported via mmsg");
  }

  function getFocusedScreen() {
    return null;
  }
}
