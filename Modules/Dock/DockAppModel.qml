import QtQuick
import Quickshell
import Quickshell.Wayland
import "../../Helpers/DesktopIdentity.js" as DesktopIdentity
import "../../Helpers/DockModel.js" as DockModel
import qs.Commons
import qs.Services.UI

// The apps and separators one dock shows on one output. The floating and the attached dock
// each hold one, so both follow the same windows, pins and settings.
Scope {
  id: root

  property ShellScreen screen: null

  property var rows: []
  // Open windows, the last used one first.
  property var recentWindows: []
  property var windowNumbers: null
  // The kept items the rows show.
  property var knownItems: []
  // Transient order from dragging and from the first time each app was seen.
  property var sessionOrder: []

  function displayName(appId) {
    return DesktopIdentity.displayName(appId, DesktopEntries);
  }

  function update() {
    const grouped = Settings.data.dock.groupApps;
    const onlySameOutput = Settings.data.dock.onlySameOutput;
    const pinnedStatic = Settings.data.dock.pinnedStatic;
    const pins = DockItemsService.items();
    const open = Array.from(ToplevelManager.toplevels.values);
    const numbers = DockModel.numberWindows(windowNumbers, open);
    const recency = DockModel.noteActive(recentWindows, ToplevelManager.activeToplevel, open);
    const windows = open.filter(toplevel => DockModel.showsWindow(toplevel, onlySameOutput, root.screen));
    const built = DockModel.buildRows(windows, pins, pinnedStatic, DesktopIdentity.resolver(DesktopEntries), root.displayName);
    const placed = DockModel.placeSeparators(DockModel.sortRows(built, sessionOrder, grouped), pins, sessionOrder);
    const sorted = DockModel.followItems(placed, knownItems, pins);

    const next = DockModel.orderSections(grouped ? DockModel.groupRows(sorted, recency) : sorted, pins, pinnedStatic);
    next.forEach(row => {
      row.id = DockModel.rowId(row, grouped, toplevel => numbers.byWindow.get(toplevel));
      row.name = row.type === "separator" ? "" : root.displayName(row.appId) || row.appId;
    });

    windowNumbers = numbers;
    recentWindows = recency;
    knownItems = pins;
    rows = next;
    // Sorted rows have the known order already, and each new one its place in it
    sessionOrder = DockModel.reconcileOrder([], sorted, grouped);
  }

  function reorder(from, to) {
    const moved = DockModel.moveRow(rows, from, to);
    if (moved === rows)
      return;
    const ordered = DockItemsService.arranged(moved);
    rows = DockModel.orderSections(moved, ordered, Settings.data.dock.pinnedStatic);
    sessionOrder = rows.map(row => DockModel.rowKey(row, Settings.data.dock.groupApps));
    knownItems = ordered;
    DockItemsService.store(ordered);
  }

  // Keeps a row's app before another kept row, or after the last one.
  function keep(row, before) {
    DockItemsService.keep(row.appId, before?.appId ?? "");
  }

  function remove(row) {
    DockItemsService.remove(row.appId);
  }

  // An app's open windows on every output.
  function countWindows(appId) {
    const resolveId = DesktopIdentity.resolver(DesktopEntries);
    return Array.from(ToplevelManager.toplevels.values).filter(toplevel => DesktopIdentity.sameApp(toplevel.appId, appId, resolveId)).length;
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
