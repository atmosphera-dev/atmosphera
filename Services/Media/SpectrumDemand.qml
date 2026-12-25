import QtQuick
import "../../Helpers" as Helpers
import qs.Services.Media

// One view's own claim on the audio spectrum. With `view` set, it counts only
// while that item and its window are visible; clipping and overlap don't matter.
Helpers.DemandLease {
  id: root

  required property bool needed
  property Item view: null

  wanted: needed && (view === null || isShown(view))
  acquire: label => SpectrumService.acquireDemand(label)
  release: receipt => SpectrumService.releaseDemand(receipt)

  function isShown(item: Item): bool {
    return item.visible && (item.Window.window?.visible ?? false);
  }
}
