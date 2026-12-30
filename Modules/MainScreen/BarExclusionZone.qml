import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Services.Compositor
import qs.Services.UI

/**
* BarExclusionZone - Invisible PanelWindow that reserves exclusive space for the bar
*
* This is a minimal window that works with the compositor to reserve space,
* while the actual bar UI is rendered in MainScreen.
*/
PanelWindow {
  id: root

  // Edge to anchor to and thickness to reserve: all of the bar, or its frame
  property string edge: Settings.getBarPositionForScreen(screen?.name)
  property real thickness: (edge === Settings.getBarPositionForScreen(screen?.name)) ? BarService.barDepth(screen?.name ?? "") : (Settings.data.bar.frameThickness ?? 12)

  // Allow users to enable a 1-physical-pixel inset for the exclusion zone so window borders can bleed under the bar
  readonly property real bleedOffset: Settings.data.bar.enableExclusionZoneInset ? 1.0 : 0.0
  readonly property real bleedInset: {
    const info = CompositorService.displayScales[screen?.name];
    const scale = (info && info.scale) ? info.scale : 1.0;
    return bleedOffset / scale;
  }

  // Invisible - just reserves space
  color: "transparent"

  mask: Region {}

  // Wayland layer shell configuration
  WlrLayershell.layer: WlrLayer.Top
  WlrLayershell.namespace: "atmosphera-bar-exclusion-" + edge + "-" + (screen?.name || "unknown")
  WlrLayershell.exclusionMode: BarService.reservesSpace(screen?.name ?? "") ? ExclusionMode.Auto : ExclusionMode.Ignore

  // Anchor based on specified edge
  anchors {
    top: edge === "top"
    bottom: edge === "bottom"
    left: edge === "left" || edge === "top" || edge === "bottom"
    right: edge === "right" || edge === "top" || edge === "bottom"
  }

  // Size based on orientation
  implicitWidth: {
    if (edge === "left" || edge === "right") {
      return thickness - bleedInset;
    }
    return 0; // Auto-width when left/right anchors are true
  }

  implicitHeight: {
    if (edge === "top" || edge === "bottom") {
      return thickness - bleedInset;
    }
    return 0; // Auto-height when top/bottom anchors are true
  }

  onBackingWindowVisibleChanged: {
    if (backingWindowVisible)
      BarService.rowPlaced(screen?.name ?? "");
  }

  Component.onCompleted: {
    Logger.d("BarExclusionZone", "Created for screen:", screen?.name);
  }
}
