import QtQuick
import Quickshell
import Quickshell.Wayland
import "../../Helpers/DesktopIdentity.js" as DesktopIdentity
import "../../Helpers/DockModel.js" as DockModel
import qs.Commons

// The apps one dock shows on one output. The floating and the attached dock
// each hold one, so both follow the same windows, pins and settings.
Scope {
  id: root

  property ShellScreen screen: null

  property var rows: []
  // Open windows, the last used one first.
  property var recentWindows: []
  property var windowNumbers: null
  // Transient order from dragging and from the first time each app was seen.
  property var sessionOrder: []

  function displayName(appId) {
    return DesktopIdentity.displayName(appId, DesktopEntries);
  }

  function update() {
    const grouped = Settings.data.dock.groupApps;
    const onlySameOutput = Settings.data.dock.onlySameOutput;
    const pinnedStatic = Settings.data.dock.pinnedStatic;
    const pins = Settings.data.dock.pinnedApps || [];
    const open = Array.from(ToplevelManager.toplevels.values);
    const numbers = DockModel.numberWindows(windowNumbers, open);
    const recency = DockModel.noteActive(recentWindows, ToplevelManager.activeToplevel, open);
    const windows = open.filter(toplevel => DockModel.showsWindow(toplevel, onlySameOutput, root.screen));
    const built = DockModel.buildRows(windows, pins, pinnedStatic, DesktopIdentity.resolver(DesktopEntries), root.displayName);
    const sorted = DockModel.sortRows(built, sessionOrder, grouped);

    const next = DockModel.orderSections(grouped ? DockModel.groupRows(sorted, recency) : sorted, pins, pinnedStatic);
    next.forEach(row => {
      row.id = DockModel.rowId(row, grouped, toplevel => numbers.byWindow.get(toplevel));
      row.name = root.displayName(row.appId) || row.appId;
    });

    windowNumbers = numbers;
    recentWindows = recency;
    rows = next;
    sessionOrder = DockModel.reconcileOrder(sessionOrder, rows, grouped);
  }

  function reorder(from, to) {
    const moved = DockModel.moveRow(rows, from, to);
    if (moved === rows)
      return;
    const pins = Settings.data.dock.pinnedApps || [];
    const ordered = DesktopIdentity.orderPins(pins, moved, DesktopIdentity.resolver(DesktopEntries));
    rows = DockModel.orderSections(moved, ordered, Settings.data.dock.pinnedStatic);
    sessionOrder = rows.map(row => DockModel.rowKey(row, Settings.data.dock.groupApps));
    if (JSON.stringify(ordered) !== JSON.stringify(pins))
      Settings.data.dock.pinnedApps = ordered;
  }

  function followOutputChange() {
    if (Settings.data.dock.onlySameOutput)
      update();
  }

  Component.onCompleted: update()
  onScreenChanged: update()

  Connections {
    target: ToplevelManager.toplevels
    function onValuesChanged() {
      root.update();
    }
  }

  Connections {
    target: ToplevelManager
    function onActiveToplevelChanged() {
      root.update();
    }
  }

  // A window moving between outputs leaves the window list unchanged.
  Instantiator {
    model: ToplevelManager.toplevels
    delegate: Connections {
      required property var modelData
      target: modelData
      function onScreensChanged() {
        root.followOutputChange();
      }
    }
  }

  Connections {
    target: Settings.data.dock
    function onPinnedAppsChanged() {
      root.update();
    }
    function onPinnedStaticChanged() {
      root.update();
    }
    function onOnlySameOutputChanged() {
      root.update();
    }
    function onGroupAppsChanged() {
      root.update();
    }
  }

  // Names and aliases resolve through the desktop entries.
  Connections {
    target: DesktopEntries.applications
    function onValuesChanged() {
      root.update();
    }
  }
}
