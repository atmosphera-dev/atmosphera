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
  // Presses the app's icon the way assistive technology does, so the job goes
  // through the view and the dock's controller. The programs open no window, so
  // the dock would take the previous job's app for one that is still starting.
  function pressDockIcon(appId) {
    dockController.startingApps.forEach(dockController.forgetStart);
    const find = item => item.appId === appId && item.objectName === "dockItem" ? item : Array.from(item.children).map(find).find(found => found) ?? null;
    find(dock).pressed();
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
      pressDockIcon(job.app);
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
    DockView {
      id: dock
      width: 400
      height: 100
      entries: dockController.entries
      onActivated: (entry, button, item) => dockController.activate(entry, button, item)
    }
  }
  DockController {
    id: dockController
    screen: Quickshell.screens[0]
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
      if (root.next === 0)
        Settings.data.dock.pinnedApps = Array.from(new Set(root.jobs.filter(job => job.from === "dock").map(job => job.app)));
      const job = root.jobs[root.next++];
      try {
        root.run(job);
      } catch (error) {
        console.error("LAUNCH_CONTRACT_ERROR|" + job.name + "|" + error);
      }
    }
  }
}
