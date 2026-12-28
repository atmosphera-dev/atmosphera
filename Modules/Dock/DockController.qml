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

  function update() {
    appModel.update();
  }

  // Moves an app to the place another one has now.
  function move(entry, target) {
    const place = wanted => rows.findIndex(row => row.id === wanted.id);
    appModel.reorder(place(entry), place(target));
  }

  function closeMenu() {
    if (menu.visible)
      menu.hide();
  }

  // Asking again for the menu that is open closes it. `groupMode` overrides how
  // the windows of a grouped app are listed.
  function openMenu(entry, item, groupMode) {
    const again = menu.visible && menu.anchorItem === item;
    closeMenu();
    if (again || !screen)
      return;
    menu.menuMode = entry.kind;
    menu.show(item, entry.row, screen, groupMode);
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
    const app = ThemeIcons.findAppEntry(appId);
    if (app)
      LauncherActionService.launchApplication(app);
    else
      Logger.w("Dock", `Could not find desktop entry for pinned app: ${appId}`);
  }

  DockAppModel {
    id: appModel
    screen: root.screen
  }

  DockMenu {
    id: menu
    dockPosition: Settings.data.dock.position
    launcherWidgetSection: root._launcherWidget.section
    launcherWidgetIndex: root._launcherWidget.index
    launcherWidgetSettings: root._launcherWidget.settings
    onAppClosed: root.update
  }
}
