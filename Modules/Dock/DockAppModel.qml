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
  property var cycleIndices: ({})
  // Transient order from dragging and from the first time each app was seen.
  property var sessionOrder: []

  function displayName(appId) {
    return DesktopIdentity.displayName(appId, DesktopEntries);
  }

  function update() {
    const grouped = Settings.data.dock.groupApps;
    const onlySameOutput = Settings.data.dock.onlySameOutput;
    const windows = ToplevelManager.toplevels.values.filter(toplevel => DockModel.showsWindow(toplevel, onlySameOutput, root.screen));
    const built = DockModel.buildRows(windows, Settings.data.dock.pinnedApps || [], Settings.data.dock.pinnedStatic, DesktopIdentity.resolver(DesktopEntries), root.displayName);
    const sorted = DockModel.sortRows(built, sessionOrder, grouped);

    rows = grouped ? DockModel.groupRows(sorted, ToplevelManager.activeToplevel) : sorted;
    cycleIndices = DockModel.keepCycles(cycleIndices, rows);
    sessionOrder = DockModel.reconcileOrder(sessionOrder, rows, grouped);
  }

  // Which window of the app's group the next click shows.
  function setCycle(appId, index) {
    cycleIndices = Object.assign({}, cycleIndices, {
                                   [appId]: index
                                 });
  }

  function reorder(from, to) {
    const moved = DockModel.moveRow(rows, from, to);
    if (moved === rows)
      return;
    rows = moved;
    sessionOrder = rows.map(row => DockModel.rowKey(row, Settings.data.dock.groupApps));

    const pins = Settings.data.dock.pinnedApps || [];
    const ordered = DesktopIdentity.orderPins(pins, rows, DesktopIdentity.resolver(DesktopEntries));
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
