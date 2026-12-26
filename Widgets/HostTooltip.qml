import QtQuick
import "../Helpers/ObjectsInUse.js" as ObjectsInUse
import qs.Services.UI

// Shared controls use the consumer's capability. A refusal never falls back
// into the native shell. The legacy route remains for unmigrated consumers.
QtObject {
  id: root

  property var api: null

  Component.onCompleted: ObjectsInUse.hold(root)
  Component.onDestruction: ObjectsInUse.release(root)

  function show(item: Item, content, side = undefined, delayMs = undefined, fontFamily = undefined): void {
    if (api)
      api.showTooltip?.(item, content, {
                          side: side,
                          delayMs: delayMs,
                          fontFamily: fontFamily
                        });
    else
      TooltipService.show(item, content, side, delayMs, fontFamily);
  }

  function update(item: Item, content): void {
    if (api)
      api.updateTooltip?.(item, content);
    else
      TooltipService.updateText(content);
  }

  function hide(item: Item, legacyTarget = null): void {
    if (api)
      api.hideTooltip?.(item);
    else
      TooltipService.hide(legacyTarget);
  }
}
