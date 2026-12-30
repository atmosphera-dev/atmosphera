import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Dock
import qs.Modules.MainScreen
import qs.Services.UI

SmartPanel {
  id: root
  // The layer it is drawn in applies the opacity of the bar, or else of the panels.
  drawnWithBar: !Settings.data.dock.useSeparateOpacity
  panelBackgroundColor: drawnWithBar ? AtmoColor.mSurface : Qt.alpha(AtmoColor.mSurface, Settings.data.dock.backgroundOpacity)

  readonly property string dockPosition: Settings.data.dock.position
  readonly property bool isVertical: dockPosition === "left" || dockPosition === "right"
  readonly property bool dockHasBar: modelData && modelData.name ? BarService.isBarMonitor(modelData.name) : false
  readonly property bool barAtSameEdge: dockHasBar && Settings.getBarPositionForScreen(modelData?.name) === dockPosition
  readonly property bool dockIsFramed: Settings.data.bar.barType === "framed" && dockHasBar
  readonly property int iconSize: Math.round(12 + 24 * (Settings.data.dock.size ?? 1))
  readonly property int maxWidth: screen ? screen.width * 0.8 : 1000
  readonly property int maxHeight: screen ? screen.height * 0.8 : 1000

  // Everything that keeps the panel open. The strip that reveals it is a surface
  // of its own, whose owner reports the pointer here.
  property bool stripHovered: false
  property bool panelHovered: false
  property bool dragging: false
  readonly property bool held: stripHovered || panelHovered || dragging || controller.menuOpen
  // Leaving the dock itself closes it later than leaving only the strip.
  property bool entered: false

  onPanelHoveredChanged: entered = entered || panelHovered
  onHeldChanged: {
    if (held)
      closeTimer.stop();
    else if (isPanelOpen)
      closeTimer.restart();
  }

  onClosed: {
    closeTimer.stop();
    controller.closeMenu();
    panelHovered = false;
    dragging = false;
    entered = false;
  }

  panelAnchorTop: dockPosition === "top"
  panelAnchorBottom: dockPosition === "bottom"
  panelAnchorLeft: dockPosition === "left"
  panelAnchorRight: dockPosition === "right"
  panelAnchorHorizontalCenter: !isVertical
  panelAnchorVerticalCenter: isVertical

  forceAttachToBar: dockHasBar
  exclusiveKeyboard: false

  DockController {
    id: controller
    screen: root.screen
  }

  Timer {
    id: closeTimer
    interval: root.entered ? 1000 : 500
    onTriggered: root.close()
  }

  panelContent: Item {
    id: panelContent

    property bool allowAttach: true
    property real frameThickness: dockIsFramed && !barAtSameEdge && !Settings.data.dock.sitOnFrame ? Settings.data.bar.frameThickness : 0
    property real contentPreferredWidth: Math.round(dockView.width) - (isVertical ? frameThickness : 0)
    property real contentPreferredHeight: Math.round(dockView.height) - (!isVertical ? frameThickness : 0)

    readonly property bool hovered: dockView.hovered || surroundings.hovered
    onHoveredChanged: root.panelHovered = hovered

    Item {
      anchors.fill: dockView
      anchors.margins: -frameThickness

      // Detect hover over dock area including frame thickness
      HoverHandler {
        id: surroundings
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
      }
    }

    DockView {
      id: dockView
      width: implicitWidth
      height: implicitHeight
      anchors.top: root.dockPosition === "bottom" ? parent.top : undefined
      anchors.bottom: root.dockPosition === "top" ? parent.bottom : undefined
      anchors.left: root.dockPosition === "right" ? parent.left : undefined
      anchors.right: root.dockPosition === "left" ? parent.right : undefined

      entries: controller.entries
      activeWindow: controller.activeWindow
      recentWindows: controller.recentWindows
      launcherLook: controller.launcherLook
      startingApps: controller.startingApps
      position: root.dockPosition
      wantedIconSize: root.iconSize
      maximumLength: root.isVertical ? root.maxHeight : root.maxWidth
      still: controller.menuOpen
      backgroundOpacity: 0
      onActivated: (entry, button, item) => controller.activate(entry, button, item)
      onMenuRequested: (entry, item) => controller.openMenu(entry, item)
      onDockMenuRequested: item => controller.openDockMenu(item)
      onBackgroundPressed: controller.closeMenu()
      onMoveRequested: (entry, target) => controller.move(entry, target)
      onKeepRequested: (entry, target) => controller.keep(entry, target)
      onRemoveRequested: entry => controller.remove(entry)
      onDraggingChanged: root.dragging = dragging

      // The panel's own tooltip names the hovered entry, or says that releasing
      // the dragged one removes it.
      property DockItem tippedItem: null
      readonly property DockItem tipItem: removedItem ?? namedItem
      readonly property string tipItemText: tipText(tipItem)
      readonly property point removedPlace: Qt.point(removedItem?.x ?? 0, removedItem?.y ?? 0)

      function tipText(item: DockItem): string {
        const text = item && item === removedItem ? removalText : item?.title ?? "";
        return text.length > 40 ? text.substring(0, 37) + "..." : text;
      }

      function nameItem(): void {
        if (tippedItem)
          root.panelFeedback.hideTooltip(tippedItem, tippedItem, {
                                           immediate: controller.menuOpen
                                         });
        // Not tipItemText, which may still be the previous entry's
        const text = tipText(tipItem);
        tippedItem = text ? tipItem : null;
        if (tippedItem)
          root.panelFeedback.showTooltip(tippedItem, text, {
                                           delayMs: removedItem ? 0 : Style.tooltipDelay,
                                           side: ({
                                                    left: "right",
                                                    right: "left",
                                                    top: "bottom",
                                                    bottom: "top"
                                                  })[root.dockPosition]
                                         });
      }

      function updateName(): void {
        if (tippedItem && tippedItem === tipItem && tipItemText)
          root.panelFeedback.updateTooltip(tippedItem, tipItemText);
      }

      onTipItemChanged: nameItem()
      onTipItemTextChanged: updateName()
      // Keeps the tooltip at the dragged icon
      onRemovedPlaceChanged: updateName()

      // Tooltips are refused until the panel has opened, and the pointer can be on
      // an icon by then.
      Connections {
        target: root.panelFeedback
        function onCurrentChanged() {
          dockView.nameItem();
        }
      }
    }
  }
}
