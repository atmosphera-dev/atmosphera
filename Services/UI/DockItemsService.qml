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

  // Under any name of the app.
  function isAppKept(appId: string): bool {
    return DockItems.findApp(items(), appId, resolver()) !== "";
  }

  // Keeps an app after the last item. One that is kept already stays where it is, and
  // remove() leaves the list alone when there is nothing to remove: what a button said
  // when it was shown stays true, whatever has changed since.
  function keepApp(appId: string): void {
    store(DockItems.keepApp(items(), appId, resolver()));
  }

  // Keeps an app or a separator before another item, or after the last one.
  function keep(name: string, before: string): void {
    store(DockItems.keepBefore(items(), name, before, resolver()));
  }

  // The stored name of an app or a separator, or "".
  function find(name: string): string {
    return DockItems.find(items(), name, resolver());
  }

  // Puts an app or a separator at a place, counted from 0. One that is kept moves.
  function placeAt(name: string, index: int): void {
    store(DockItems.placeAt(items(), name, index, resolver()));
  }

  // Moves an item to another place.
  function move(name: string, index: int): void {
    if (find(name))
      placeAt(name, index);
  }

  function remove(name: string): void {
    store(DockItems.remove(items(), name, resolver()));
  }

  // Adds a separator after the last item, or at a place, and tells its name.
  function addSeparator(index = -1): string {
    const list = items(), name = DockItems.newSeparator(list);
    placeAt(name, index < 0 ? list.length : index);
    return name;
  }

  // Adds a separator right after an item that is still kept.
  function addSeparatorAfter(name: string): void {
    store(DockItems.addSeparatorAfter(items(), name, resolver()));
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
