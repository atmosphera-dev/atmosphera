import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Bar.Widgets
import qs.Modules.DesktopWidgets.Widgets
import qs.Modules.Dock
import qs.Services.Compositor
import qs.Services.Theming
import qs.Services.UI

// Starts what launch-contract-regression.py asks for, through the shell's own
// entry points, on whichever compositor the environment names.
ShellRoot {
  id: root
  readonly property var jobs: JSON.parse(Quickshell.env("LAUNCH_JOBS"))
  readonly property string route: Quickshell.env("LAUNCH_ROUTE")
  property int next: 0

  function wantedCompositor() {
    const chosen = {
      sway: CompositorService.isSway,
      hyprland: CompositorService.isHyprland,
      mango: CompositorService.isMango
    };
    const wanted = route.replace("-lua", "");
    return Object.keys(chosen).every(name => chosen[name] === (name === wanted));
  }
  function backendReady() {
    const backend = CompositorService.backend;
    return !!backend && (!route.startsWith("hyprland") || (backend.dispatchModeChecked && backend.useLuaDispatch === (route === "hyprland-lua")));
  }
  function findFunction(item, name) {
    if (!item)
      return null;
    if (typeof item[name] === "function")
      return item;
    for (const child of item.children ?? []) {
      const found = findFunction(child, name);
      if (found)
        return found;
    }
    return null;
  }
  function run(job) {
    if (job.spawn) {
      CompositorService.spawn(job.spawn);
      return;
    }
    Settings.data.appLauncher.customLaunchPrefixEnabled = !!job.prefix;
    Settings.data.appLauncher.customLaunchPrefix = job.prefix ?? "";
    Settings.data.appLauncher.terminalCommand = job.terminal ?? "";
    switch (job.from) {
    case "launcher":
      LauncherActionService.launchApplication(DesktopEntries.byId(job.app));
      break;
    case "dock":
      findFunction(dock, "launchAppById").launchAppById(job.app);
      break;
    case "taskbar":
      taskbar.launchPinnedApp(job.app);
      break;
    case "shortcut":
      shortcut.widgetData = {
        id: "AppShortcut",
        appId: job.app,
        params: job.params ?? [],
        environmentVars: job.environment ?? []
      };
      shortcut.launch();
      break;
    }
  }

  PluginThemeSource {
    id: themeSource
    styleValues: Style
    palette: AtmoColor
    barSizes: Style
  }
  FloatingWindow {
    implicitWidth: 800
    implicitHeight: 200
    Taskbar {
      id: taskbar
      screen: Quickshell.screens[0]
    }
    DesktopAppShortcut {
      id: shortcut
      screen: Quickshell.screens[0]
      theme: themeSource.values
      widgetData: ({
                     id: "AppShortcut",
                     appId: ""
                   })
    }
    DockContent {
      id: dock
      width: 400
      height: 100
      dockRoot: dockStub
      extraTop: 0
      extraBottom: 0
      extraLeft: 0
      extraRight: 0
    }
  }
  Item {
    id: dockStub
    property bool anyAppHovered: false
    property bool autoHide: false
    property var currentContextMenu: null
    property var dockApps: []
    property bool dockHovered: false
    property string dockPosition: "bottom"
    property int dragSourceIndex: -1
    property int dragTargetIndex: -1
    property var groupCycleIndices: ({})
    property bool hidden: false
    property real iconSize: 48
    property bool isVertical: false
    property real maxHeight: 400
    property real maxWidth: 400
    property bool menuHovered: false
    property var modelData: Quickshell.screens[0]
    property bool peekHovered: false
    property var screen: Quickshell.screens[0]
    property Timer hideTimer: Timer {}
    property Timer showTimer: Timer {}
    property Timer unloadTimer: Timer {}
    function closeAllContextMenus() {
    }
    function getAppNameFromDesktopEntry(appId) {
      return appId;
    }
    function reorderApps() {
    }
    function setGroupCycle() {
    }
    function updateDockApps() {
    }
  }

  Timer {
    interval: 700
    running: true
    repeat: true
    onTriggered: {
      if (!root.wantedCompositor()) {
        console.error("LAUNCH_CONTRACT_ERROR|" + root.route + "|the shell chose another compositor");
        Qt.quit();
        return;
      }
      if (root.next === 0 && (!Settings.isLoaded || !root.backendReady() || !root.jobs.every(job => !job.app || DesktopEntries.byId(job.app))))
        return;
      if (root.next === root.jobs.length) {
        console.info("LAUNCH_CONTRACT_DONE");
        Qt.quit();
        return;
      }
      const job = root.jobs[root.next++];
      try {
        root.run(job);
      } catch (error) {
        console.error("LAUNCH_CONTRACT_ERROR|" + job.name + "|" + error);
      }
    }
  }
}
