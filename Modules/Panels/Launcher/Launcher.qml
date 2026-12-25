import QtQuick
import QtQuick.Controls
import Quickshell

import "../../../Helpers/ViewportGeometry.js" as ViewportGeometry
import "Helpers/LauncherSelection.js" as LauncherSelection
import qs.Commons
import qs.Modules.MainScreen
import qs.Services.UI
import qs.Widgets

SmartPanel {
  id: root
  handlesOwnKeys: true
  closeWithEscape: false

  // Disable when overlay mode is enabled (LauncherOverlayWindow handles it)
  enabled: !Settings.data.appLauncher.overviewLayer
  visible: !Settings.data.appLauncher.overviewLayer

  // Reference to core (set after panelContent loads)
  property var launcherCoreRef: null
  onLauncherCoreRefChanged: Qt.callLater(PanelService.applyLauncherRequestSeed)

  // Expose core launcher for external access (e.g., IPC)
  readonly property string searchText: launcherCoreRef ? launcherCoreRef.searchText : ""
  readonly property int selectedIndex: launcherCoreRef ? launcherCoreRef.selectedIndex : 0
  readonly property var results: launcherCoreRef ? launcherCoreRef.results : []
  readonly property var activeProvider: launcherCoreRef ? launcherCoreRef.activeProvider : null
  readonly property var currentProvider: launcherCoreRef ? launcherCoreRef.currentProvider : null
  readonly property bool isGridView: launcherCoreRef ? launcherCoreRef.isGridView : false
  readonly property int gridColumns: launcherCoreRef ? launcherCoreRef.gridColumns : 5

  function setSearchText(text) {
    if (launcherCoreRef)
      launcherCoreRef.setSearchText(text);
  }

  // Preview panel support
  readonly property bool previewActive: !!launcherCoreRef && LauncherSelection.previewable(launcherCoreRef.selection, Settings.data.appLauncher.enableClipPreview)
  readonly property int previewPanelWidth: Math.round(400 * Style.uiScaleRatio)
  // Follows from the size and place the body has after its animation.
  readonly property real previewGap: panelRegion ? ViewportGeometry.gapBeside(panelAnchorRight, panelRegion.targetX, panelRegion.targetWidth, previewPanelWidth, Style.marginM, root.width) : 0
  // Without room beside the body there is no preview.
  readonly property bool previewShown: previewActive && previewGap >= 0

  // Panel sizing
  readonly property int listPanelWidth: Math.round(500 * Style.uiScaleRatio)
  readonly property int totalBaseWidth: listPanelWidth + Style.margin2L

  preferredWidth: totalBaseWidth
  preferredHeight: Math.round(600 * Style.uiScaleRatio)
  preferredWidthRatio: 0.25
  preferredHeightRatio: 0.5

  // Positioning
  readonly property string screenBarPosition: Settings.getBarPositionForScreen(screen?.name)
  readonly property string panelPosition: {
    if (Settings.data.appLauncher.position === "follow_bar") {
      if (screenBarPosition === "left" || screenBarPosition === "right") {
        return `center_${screenBarPosition}`;
      } else {
        return `${screenBarPosition}_center`;
      }
    } else {
      return Settings.data.appLauncher.position;
    }
  }
  panelAnchorHorizontalCenter: !root.useButtonPosition && (panelPosition === "center" || panelPosition.endsWith("_center"))
  panelAnchorVerticalCenter: !root.useButtonPosition && panelPosition === "center"
  panelAnchorLeft: !root.useButtonPosition && panelPosition !== "center" && panelPosition.endsWith("_left")
  panelAnchorRight: !root.useButtonPosition && panelPosition !== "center" && panelPosition.endsWith("_right")
  panelAnchorBottom: !root.useButtonPosition && panelPosition.startsWith("bottom_")
  panelAnchorTop: !root.useButtonPosition && panelPosition.startsWith("top_")

  Timer {
    id: immediateCloseTimer
    interval: 0
    property int generation: -1
    onRunningChanged: {
      if (running)
        generation = root.presentationGeneration;
    }
    onTriggered: {
      if (generation === root.presentationGeneration && root.isPanelOpen && !root.isClosing)
        root.closeImmediately();
    }
  }

  panelContent: Rectangle {
    id: ui
    color: "transparent"
    opacity: launcherCore.resultsReady ? 1.0 : 0.0

    Component.onCompleted: root.launcherCoreRef = launcherCore

    Behavior on opacity {
      NumberAnimation {
        duration: Style.animationFast
        easing.type: Easing.OutCirc
      }
    }

    // Preview Panel (external) - uses provider's preview component
    NDropShadow {
      source: previewBox
      anchors.fill: previewBox
      autoPaddingEnabled: true
      visible: previewBox.visible
      z: previewBox.z - 1
    }

    NBox {
      id: previewBox
      visible: root.previewShown
      width: root.previewPanelWidth
      height: Math.min(Math.round(400 * Style.uiScaleRatio), ViewportGeometry.availableExtent(root.panelRegion.targetHeight, Style.marginL, Style.marginL, false))
      forceOpaque: true // no blur for now
      x: root.panelAnchorRight ? -(root.previewPanelWidth + root.previewGap) : ui.width + root.previewGap
      y: {
        var view = launcherCore.resultsView;
        if (!view)
          return Style.marginL;
        var row = launcherCore.isGridView ? Math.floor(launcherCore.selectedIndex / launcherCore.gridColumns) : launcherCore.selectedIndex;
        var gridCellSize = Math.floor((root.listPanelWidth - Style.margin2XS - ((launcherCore.targetGridColumns - 1) * Style.marginS)) / launcherCore.targetGridColumns);
        var itemHeight = launcherCore.isGridView ? (gridCellSize + Style.marginXXS) : (launcherCore.entryHeight + (view.spacing || 0));
        var yPos = row * itemHeight - (view.contentY || 0);
        var mapped = view.mapToItem(ui, 0, yPos);
        return Math.max(Style.marginL, Math.min(mapped.y, ui.height - previewBox.height - Style.marginL));
      }
      z: -1

      opacity: visible ? 1.0 : 0.0
      Behavior on opacity {
        NumberAnimation {
          duration: Style.animationFast
        }
      }
      Behavior on y {
        NumberAnimation {
          duration: Style.animationFast
          easing.type: Easing.OutCubic
        }
      }

      LauncherPreview {
        anchors.fill: parent
        active: root.previewShown
        selection: launcherCore.selection
      }
    }

    // Core launcher (state, providers, UI)
    LauncherCore {
      id: launcherCore
      anchors.fill: parent
      screen: root.screen
      isOpen: root.keyboardActive
      onRequestClose: root.close()
      // Defer so the signal emission completes before SmartPanel
      // sets isPanelOpen=false and the contentLoader destroys us.
      onRequestCloseImmediately: immediateCloseTimer.restart()
    }
  }
}
