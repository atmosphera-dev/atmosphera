import QtQuick
import Quickshell
import Quickshell.Wayland
import "../../Helpers/DockModel.js" as DockModel
import qs.Commons
import qs.Services.System
import qs.Services.UI

// One dock's state and what its entries do. The floating and the attached dock
// each hold one and connect it to their view.
Scope {
  id: root

  property ShellScreen screen: null

  readonly property alias rows: appModel.rows
  readonly property alias recentWindows: appModel.recentWindows
  readonly property var activeWindow: ToplevelManager.activeToplevel
  readonly property alias menuOpen: menu.visible
  readonly property var entries: DockModel.entries(rows, {
                                                     showLauncher: Settings.data.dock.showLauncherIcon,
                                                     launcherPosition: Settings.data.dock.launcherPosition,
                                                     pinnedStatic: Settings.data.dock.pinnedStatic
                                                   })

  readonly property var _launcherWidget: DockModel.launcherWidget(screen ? Settings.getBarWidgetsForScreen(screen.name) : Settings.data.bar.widgets)
  readonly property var launcherLook: DockModel.launcherLook(Settings.data.dock, _launcherWidget.settings, BarWidgetRegistry.widgetMetadata["Launcher"])

  // Apps started here that have no new window yet, as {appId, windows}.
  property var starting: []
  readonly property var startingApps: starting.map(app => app.appId)

  function update() {
    appModel.update();
  }

  // Moves an app to the place another one has now.
  function move(entry, target) {
    const place = wanted => rows.findIndex(row => row.id === wanted.id);
    appModel.reorder(place(entry), place(target));
  }

  // Keeps a running app at the place another one, or the divider, has now.
  function keep(entry, target) {
    appModel.keep(entry.row, target.row);
  }

  function remove(entry) {
    appModel.remove(entry.row);
  }

  function closeMenu() {
    if (menu.visible)
      menu.hide();
  }

  // `groupMode` overrides how the windows of a grouped app are listed.
  function openMenu(entry, item, groupMode) {
    showMenu(entry.kind, item, entry.row, groupMode);
  }

  // The dock's own menu, at one of its items.
  function openDockMenu(item) {
    showMenu("dock", item, null);
  }

  // Asking again for the menu that is open closes it.
  function showMenu(mode, item, row, groupMode) {
    const again = menu.visible && menu.anchorItem === item && menu.menuMode === mode;
    closeMenu();
    if (again || !screen)
      return;
    menu.menuMode = mode;
    menu.show(item, row, screen, groupMode);
  }

  function activate(entry, button, item) {
    closeMenu();
    if (entry.kind === "launcher") {
      if (screen)
        PanelService.toggleLauncher(screen);
    } else if (button === Qt.MiddleButton) {
      closeWindow(DockModel.recentWindow(entry.row.toplevels, recentWindows));
    } else if (!entry.row.toplevels.length) {
      launchApp(entry.row.appId);
    } else if (Settings.data.dock.groupClickAction === "list" && entry.row.toplevels.length > 1) {
      openMenu(entry, item, "list");
    } else {
      DockModel.nextWindow(entry.row.toplevels, activeWindow, recentWindows)?.activate();
    }
  }

  function closeWindow(toplevel) {
    if (!toplevel?.close)
      return;
    toplevel.close();
    Qt.callLater(root.update);
  }

  function launchApp(appId) {
    if (startingApps.includes(appId))
      return;
    const app = ThemeIcons.findAppEntry(appId);
    if (app) {
      starting = starting.concat([
                                   {
                                     appId: appId,
                                     windows: appModel.countWindows(appId)
                                   }
                                 ]);
      LauncherActionService.launchApplication(app);
    } else {
      Logger.w("Dock", `Could not find desktop entry for pinned app: ${appId}`);
    }
  }

  // With every update of the windows
  onRowsChanged: {
    if (starting.length)
      starting = DockModel.stillStarting(starting, appModel.countWindows);
  }

  function forgetStart(appId) {
    starting = starting.filter(app => app.appId !== appId);
  }

  // An app may take longer, or never open a window.
  Instantiator {
    id: startTimers
    model: ScriptModel {
      values: root.startingApps
    }
    delegate: Timer {
      required property string modelData
      interval: 10000
      running: true
      onTriggered: root.forgetStart(modelData)
    }
  }

  DockAppModel {
    id: appModel
    screen: root.screen
  }

  DockMenu {
    id: menu
    dockPosition: Settings.data.dock.position
    recentWindows: root.recentWindows
    launcherWidgetSection: root._launcherWidget.section
    launcherWidgetIndex: root._launcherWidget.index
    launcherWidgetSettings: root._launcherWidget.settings
    onAppClosed: root.update
  }
}
