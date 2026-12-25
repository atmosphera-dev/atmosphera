import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Dock
import qs.Modules.MainScreen

SmartPanel {
  id: root
  panelBackgroundColor: Qt.alpha(AtmoColor.mSurface, Settings.data.dock.backgroundOpacity)

  readonly property string dockPosition: Settings.data.dock.position
  readonly property bool isVertical: dockPosition === "left" || dockPosition === "right"
  readonly property bool dockHasBar: modelData && modelData.name ? (Settings.data.bar.monitors.includes(modelData.name) || (Settings.data.bar.monitors.length === 0)) : false
  readonly property bool barAtSameEdge: dockHasBar && Settings.getBarPositionForScreen(modelData?.name) === dockPosition
  readonly property bool dockIsFramed: Settings.data.bar.barType === "framed" && dockHasBar
  property bool isDockHovered: false
  property bool panelHovered: false
  readonly property int iconSize: Math.round(12 + 24 * (Settings.data.dock.size ?? 1))
  readonly property int maxWidth: screen ? screen.width * 0.8 : 1000
  readonly property int maxHeight: screen ? screen.height * 0.8 : 1000
  readonly property bool autoHide: false
  readonly property int hideDelay: 1000
  readonly property int showDelay: 100

  // Shared state with dock content
  property bool dockHovered: false
  property bool anyAppHovered: false
  property bool menuHovered: false
  property bool hidden: false
  property bool peekHovered: false

  // Track the currently open context menu
  property var currentContextMenu: null

  DockAppModel {
    id: appModel
    screen: root.screen
  }
  readonly property var dockApps: appModel.rows
  readonly property var groupCycleIndices: appModel.cycleIndices

  // Drag and Drop state for visual feedback
  property int dragSourceIndex: -1
  property int dragTargetIndex: -1

  property alias hideTimer: hideTimer
  property alias showTimer: showTimer

  onMenuHoveredChanged: {
    if (!menuHovered && !panelHovered) {
      hoverCloseTimer.restart();
    }
  }

  onAnyAppHoveredChanged: {
    if (anyAppHovered) {
      hoverCloseTimer.stop();
    } else if (!panelHovered && !menuHovered && !dockHovered && !isDockHovered) {
      hoverCloseTimer.restart();
    }
  }

  onClosed: {
    hoverCloseTimer.stop();
    isDockHovered = false;
  }

  onOpened: {
    // Don't auto-start close timer here — the peek zone's onExited in Dock.qml
    // starts hideTimer which checks panel.isDockHovered, giving the user time
    // to move into the panel without it closing prematurely.
  }

  panelAnchorTop: dockPosition === "top"
  panelAnchorBottom: dockPosition === "bottom"
  panelAnchorLeft: dockPosition === "left"
  panelAnchorRight: dockPosition === "right"
  panelAnchorHorizontalCenter: !isVertical
  panelAnchorVerticalCenter: isVertical

  forceAttachToBar: dockHasBar
  exclusiveKeyboard: false

  // when dragging ended but the cursor is outside the dock area, restart the timer
  onDragSourceIndexChanged: {
    if (dragSourceIndex === -1) {
      if (autoHide && !dockHovered && !anyAppHovered && !peekHovered && !menuHovered) {
        hideTimer.restart();
      }
    }
  }

  // Function to close any open context menu
  function closeAllContextMenus() {
    if (currentContextMenu && currentContextMenu.visible) {
      currentContextMenu.hide();
    }
  }

  function reorderApps(fromIndex, toIndex) {
    appModel.reorder(fromIndex, toIndex);
  }

  function setGroupCycle(appId, index) {
    appModel.setCycle(appId, index);
  }

  function getAppNameFromDesktopEntry(appId) {
    return appModel.displayName(appId);
  }

  function updateDockApps() {
    appModel.update();
  }

  Timer {
    id: hideTimer
    interval: hideDelay
    onTriggered: {}
  }

  Timer {
    id: showTimer
    interval: showDelay
    onTriggered: {}
  }

  Timer {
    id: hoverCloseTimer
    interval: hideDelay
    onTriggered: {
      if (root.dockHovered || root.isDockHovered || root.anyAppHovered || root.menuHovered || (root.currentContextMenu && root.currentContextMenu.visible)) {
        restart();
        return;
      }
      root.isDockHovered = false;
      root.close();
    }
  }

  panelContent: Item {
    id: panelContent

    property bool allowAttach: true
    property real frameThickness: dockIsFramed && !barAtSameEdge && !Settings.data.dock.sitOnFrame ? Settings.data.bar.frameThickness : 0
    property real contentPreferredWidth: Math.round(dockContainerWrapper.width) - (isVertical ? frameThickness : 0)
    property real contentPreferredHeight: Math.round(dockContainerWrapper.height) - (!isVertical ? frameThickness : 0)

    Item {
      id: hoverArea
      anchors.fill: dockContainerWrapper
      anchors.margins: -frameThickness

      // Detect hover over dock area including frame thickness
      HoverHandler {
        id: dockHoverArea
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onHoveredChanged: {
          root.panelHovered = hovered;
          if (hovered) {
            root.isDockHovered = true;
            hoverCloseTimer.stop();
          } else {
            root.isDockHovered = false;
            if (root.menuHovered || (root.currentContextMenu && root.currentContextMenu.visible)) {
              hoverCloseTimer.stop();
            } else {
              hoverCloseTimer.restart();
            }
          }
        }
      }
    }

    Item {
      id: dockContainerWrapper
      readonly property real frameThickness: dockIsFramed ? Settings.data.bar.frameThickness : 0
      width: dockContent.dockContainer.width
      height: dockContent.dockContainer.height
      anchors.top: root.dockPosition === "bottom" ? parent.top : undefined
      anchors.bottom: root.dockPosition === "top" ? parent.bottom : undefined
      anchors.left: root.dockPosition === "right" ? parent.left : undefined
      anchors.right: root.dockPosition === "left" ? parent.right : undefined

      DockContent {
        id: dockContent
        anchors.fill: parent
        dockRoot: root
        tooltipApi: root.panelFeedback
        extraTop: 0
        extraBottom: 0
        extraLeft: 0
        extraRight: 0
      }
    }
  }
}
