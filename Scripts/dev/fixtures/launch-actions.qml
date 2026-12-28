import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Bar.Widgets
import qs.Services.Compositor
import qs.Services.Theming

// Picks an app's own action in the taskbar's and the workspace widget's menu,
// as launch-contract-regression.py asks.
ShellRoot {
  id: root
  readonly property var jobs: JSON.parse(Quickshell.env("LAUNCH_JOBS"))
  property int next: 0

  function run(job) {
    Settings.data.appLauncher.customLaunchPrefixEnabled = !!job.prefix;
    Settings.data.appLauncher.customLaunchPrefix = job.prefix;
    Settings.data.appLauncher.terminalCommand = job.terminal;
    if (job.from === "taskbar")
      taskbar.openTaskbarContextMenu(taskbar, "window", job.app);
    else
      workspace.openGroupedContextMenu(workspace, "window", job.app);
    const row = menuApi.rows.find(row => row.label === job.action);
    if (!row)
      throw new Error("the menu has no " + job.action);
    menuApi.trigger(row.id);
  }

  PluginThemeSource {
    id: themeSource
    styleValues: Style
    palette: AtmoColor
    barSizes: Style
  }
  QtObject {
    id: menuApi
    readonly property var theme: themeSource.values
    property var rows: []
    property var trigger: null
    function layoutFor(item) {
      return null;
    }
    function showContextMenu(item, builder, onTriggered, options) {
      rows = builder();
      trigger = onTriggered;
      return true;
    }
  }
  FloatingWindow {
    implicitWidth: 800
    implicitHeight: 200
    Taskbar {
      id: taskbar
      screen: Quickshell.screens[0]
      pluginApi: menuApi
    }
    Workspace {
      id: workspace
      screen: Quickshell.screens[0]
      pluginApi: menuApi
    }
  }

  Timer {
    interval: 700
    running: true
    repeat: true
    onTriggered: {
      if (root.next === 0 && (!Settings.isLoaded || !CompositorService.backend || !root.jobs.every(job => DesktopEntries.byId(job.app))))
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
