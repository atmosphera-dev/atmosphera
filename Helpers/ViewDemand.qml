import QtQuick

// The demand of one consumer. With `view` set, it counts only while that item
// and its window are visible; clipping and overlap don't matter.
DemandLease {
  id: root

  required property bool needed
  property Item view: null

  wanted: needed && (view === null || isShown(view))

  function isShown(item: Item): bool {
    return item.visible && (item.Window.window?.visible ?? false);
  }
}
