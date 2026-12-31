pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/DesktopIdentity.js" as DesktopIdentity
import "../../Helpers/DockItems.js" as DockItems
import qs.Commons

// Owns the items the dock keeps: dock.pinnedApps changes only here. The dock, the
// taskbar and the workspaces share them, whether or not a dock is shown.
Singleton {
  id: root

  // Apps and separators, in order.
  function items(): var {
    return Array.from(Settings.data.dock.pinnedApps || []);
  }

  // Only the apps.
  function apps(): var {
    return DockItems.apps(items());
  }

  function resolver(): var {
    return DesktopIdentity.resolver(DesktopEntries);
  }

  // Under any name of the app. A menu's label and its action both ask here.
  function isAppKept(appId: string): bool {
    return DockItems.findApp(items(), appId, resolver()) !== "";
  }

  function toggleApp(appId: string): void {
    store(DockItems.toggleApp(items(), appId, resolver()));
  }

  // Keeps an app or a separator before another item, or after the last one.
  function keep(name: string, before: string): void {
    store(DockItems.keepBefore(items(), name, before, resolver()));
  }

  // Moves an item to another place, counted from 0.
  function move(name: string, index: int): void {
    const list = items();
    if (DockItems.find(list, name, resolver()))
      store(DockItems.placeAt(list, name, index, resolver()));
  }

  function remove(name: string): void {
    store(DockItems.remove(items(), name, resolver()));
  }

  // Adds a separator after the last item.
  function addSeparator(): void {
    keep(DockItems.newSeparator(items()), "");
  }

  // Adds a separator right after an item.
  function addSeparatorAfter(name: string): void {
    const list = items(), place = list.indexOf(DockItems.find(list, name, resolver()));
    keep(DockItems.newSeparator(list), list[place + 1] ?? "");
  }

  // The items in the order of a dock's rows, not stored yet.
  function arranged(rows: var): var {
    return DockItems.arranged(items(), rows, resolver());
  }

  // Stores the order of rows that show only apps.
  function arrangeApps(rows: var): void {
    store(DockItems.arrangedApps(items(), rows, resolver()));
  }

  // Writes only what is different.
  function store(list: var): void {
    if (JSON.stringify(list) !== JSON.stringify(items()))
      Settings.data.dock.pinnedApps = list;
  }
}
