import QtQuick
import QtQuick.Shapes
import Quickshell
import Quickshell.Wayland

import "../../../Helpers/ViewportGeometry.js" as ViewportGeometry
import "Helpers/LauncherSelection.js" as LauncherSelection
import qs.Commons
import qs.Modules.MainScreen.Backgrounds
import qs.Services.UI
import qs.Widgets

// Standalone launcher window for Overlay layer mode.
// This window appears above fullscreen windows and does not attach to the bar.
Variants {
  id: launcherVariants

  model: Quickshell.screens.filter(screen => Settings.data.appLauncher.overviewLayer)

  delegate: Loader {
    id: windowLoader

    required property ShellScreen modelData

    active: (PanelService.overlayLauncherOpen && PanelService.overlayLauncherScreen === modelData) || LauncherActionService.retainsScreen(modelData)

    sourceComponent: PanelWindow {
      id: launcherWindow
      screen: windowLoader.modelData
      readonly property bool launcherOpen: PanelService.overlayLauncherOpen && PanelService.overlayLauncherScreen === windowLoader.modelData

      anchors {
        top: true
        bottom: true
        left: true
        right: true
      }

      color: "transparent"

      WlrLayershell.namespace: "atmosphera-launcher-overlay-" + (screen?.name || "unknown")
      WlrLayershell.keyboardFocus: launcherOpen ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
      WlrLayershell.layer: WlrLayer.Overlay
      WlrLayershell.exclusionMode: ExclusionMode.Ignore
      mask: Region {
        width: launcherWindow.launcherOpen ? launcherWindow.width : 0
        height: launcherWindow.launcherOpen ? launcherWindow.height : 0
      }

      // qmllint disable missing-type
      // BackgroundEffect.blurRegion is typed as PendingRegion in Quickshell's
      // qmltypes, but only exported as `Region` — qmllint can't resolve the
      // C++ name across the export boundary.
      BackgroundEffect.blurRegion: Settings.data.general.enableBlurBehind ? launcherBlurRegion : null
      // qmllint enable missing-type
      Region {
        id: launcherBlurRegion

        Region {
          x: Math.round(launcherPanel.x)
          y: Math.round(launcherPanel.y)
          width: Math.round(launcherPanel.width)
          height: Math.round(launcherPanel.height)
          radius: Style.radiusL
          topLeftRadius: launcherPanel.topLeftCornerState === -1 ? 0 : undefined
          topRightRadius: launcherPanel.topRightCornerState === -1 ? 0 : undefined
          bottomLeftRadius: launcherPanel.bottomLeftCornerState === -1 ? 0 : undefined
          bottomRightRadius: launcherPanel.bottomRightCornerState === -1 ? 0 : undefined
        }

        Region {
          x: Math.round(previewBox.visible ? previewBox.x : 0)
          y: Math.round(previewBox.visible ? previewBox.y : 0)
          width: Math.round(previewBox.visible ? previewBox.width : 0)
          height: Math.round(previewBox.visible ? previewBox.height : 0)
          radius: Style.radiusL
        }
      }

      // Positioning logic (respects settings but doesn't attach to bar)
      readonly property string barPosition: Settings.getBarPositionForScreen(screen?.name)
      readonly property bool barIsVertical: barPosition === "left" || barPosition === "right"
      readonly property int barThickness: Math.round(Style.getBarHeightForScreen(screen?.name) + Style.marginL)

      // Only the bar's own edge is kept clear.
      function barInset(edge) {
        return barPosition === edge ? barThickness : 0;
      }

      readonly property string panelPosition: {
        var pos = Settings.data.appLauncher.position;
        if (pos === "follow_bar") {
          if (barIsVertical) {
            return "center_" + barPosition;
          } else {
            return barPosition + "_center";
          }
        }
        return pos;
      }
      readonly property bool centeredHorizontally: panelPosition === "center" || panelPosition.endsWith("_center")
      readonly property bool centeredVertically: panelPosition === "center" || panelPosition.startsWith("center_")
      readonly property real availableWidth: ViewportGeometry.availableExtent(width, barInset("left"), barInset("right"), centeredHorizontally)
      readonly property real availableHeight: ViewportGeometry.availableExtent(height, barInset("top"), barInset("bottom"), centeredVertically)

      // Preview panel support
      readonly property int listPanelWidth: Math.round(500 * Style.uiScaleRatio)
      readonly property int previewPanelWidth: Math.round(400 * Style.uiScaleRatio)
      readonly property bool previewActive: LauncherSelection.previewable(launcherCore.selection, Settings.data.appLauncher.enableClipPreview)
      readonly property bool previewBefore: panelPosition.endsWith("_right")
      readonly property real previewGap: ViewportGeometry.gapBeside(previewBefore, launcherPanel.x, launcherPanel.width, previewPanelWidth, Style.marginM, width)
      // Without room beside the body there is no preview.
      readonly property bool previewShown: previewActive && previewGap >= 0

      // Dimmer background (click to close)
      Rectangle {
        anchors.fill: parent
        visible: launcherWindow.launcherOpen
        color: Qt.alpha(AtmoColor.mSurface, Settings.data.general.dimmerOpacity)

        MouseArea {
          anchors.fill: parent
          onClicked: PanelService.closeOverlayLauncher()
        }
      }

      // Shadow for launcher panel
      NDropShadow {
        source: launcherPanel
        anchors.fill: launcherPanel
        autoPaddingEnabled: true
      }

      // Launcher panel with position-based anchoring
      Item {
        id: launcherPanel
        visible: launcherWindow.launcherOpen
        width: Math.min(Math.round(Math.max(parent.width * 0.25, launcherWindow.listPanelWidth + Style.margin2L * 2)), launcherWindow.availableWidth)
        height: Math.min(Math.round(Math.max(parent.height * 0.5, 600 * Style.uiScaleRatio)), launcherWindow.availableHeight)
        clip: false

        // Entrance animation
        opacity: 0
        transformOrigin: {
          if (touchingTop && touchingLeft)
            return Item.TopLeft;
          if (touchingTop && touchingRight)
            return Item.TopRight;
          if (touchingBottom && touchingLeft)
            return Item.BottomLeft;
          if (touchingBottom && touchingRight)
            return Item.BottomRight;
          if (touchingTop)
            return Item.Top;
          if (touchingBottom)
            return Item.Bottom;
          if (touchingLeft)
            return Item.Left;
          if (touchingRight)
            return Item.Right;
          return Item.Center;
        }

        Component.onCompleted: {
          opacity = 1;
        }

        Behavior on opacity {
          NumberAnimation {
            duration: Style.animationNormal
            easing.type: Easing.OutCubic
          }
        }

        // Horizontal positioning
        anchors.horizontalCenter: launcherWindow.centeredHorizontally ? parent.horizontalCenter : undefined
        anchors.left: panelPosition.endsWith("_left") ? parent.left : undefined
        anchors.right: panelPosition.endsWith("_right") ? parent.right : undefined

        // Vertical positioning
        anchors.verticalCenter: launcherWindow.centeredVertically ? parent.verticalCenter : undefined
        anchors.top: panelPosition.startsWith("top_") ? parent.top : undefined
        anchors.bottom: panelPosition.startsWith("bottom_") ? parent.bottom : undefined

        // Margins - only add bar clearance on the bar's edge
        anchors.leftMargin: launcherWindow.barInset("left")
        anchors.rightMargin: launcherWindow.barInset("right")
        anchors.topMargin: launcherWindow.barInset("top")
        anchors.bottomMargin: launcherWindow.barInset("bottom")

        // Edge detection - based on position setting and bar location
        readonly property bool touchingLeft: panelPosition.endsWith("_left") && barPosition !== "left"
        readonly property bool touchingRight: panelPosition.endsWith("_right") && barPosition !== "right"
        readonly property bool touchingTop: panelPosition.startsWith("top_") && barPosition !== "top"
        readonly property bool touchingBottom: panelPosition.startsWith("bottom_") && barPosition !== "bottom"

        // Corner states based on edge touching
        // State 0: Normal rounded, State 1: Horizontal inversion, State 2: Vertical inversion
        readonly property int topLeftCornerState: {
          if (touchingLeft && touchingTop)
            return 0;
          if (touchingLeft)
            return 2;
          if (touchingTop)
            return 1;
          return 0;
        }
        readonly property int topRightCornerState: {
          if (touchingRight && touchingTop)
            return 0;
          if (touchingRight)
            return 2;
          if (touchingTop)
            return 1;
          return 0;
        }
        readonly property int bottomLeftCornerState: {
          if (touchingLeft && touchingBottom)
            return 0;
          if (touchingLeft)
            return 2;
          if (touchingBottom)
            return 1;
          return 0;
        }
        readonly property int bottomRightCornerState: {
          if (touchingRight && touchingBottom)
            return 0;
          if (touchingRight)
            return 2;
          if (touchingBottom)
            return 1;
          return 0;
        }

        // Background with inverted corners - extends beyond panel for inverted corners
        NShape {
          id: panelShape
          // Extend shape to allow inverted corners to render outside panel bounds
          x: -radius
          y: -radius
          width: launcherPanel.width + radius * 2
          height: launcherPanel.height + radius * 2
          visible: panelW > 0 && panelH > 0
          opacity: launcherPanel.opacity
          layer.enabled: true

          readonly property real radius: Style.radiusL

          // Panel dimensions (for path calculations)
          readonly property real panelW: launcherPanel.width
          readonly property real panelH: launcherPanel.height

          // Helper functions for corner rendering
          function getMultX(state) {
            return state === 1 ? -1 : 1;
          }
          function getMultY(state) {
            return state === 2 ? -1 : 1;
          }
          function getArcDir(multX, multY) {
            return ((multX < 0) !== (multY < 0)) ? PathArc.Counterclockwise : PathArc.Clockwise;
          }

          readonly property real tlMultX: getMultX(launcherPanel.topLeftCornerState)
          readonly property real tlMultY: getMultY(launcherPanel.topLeftCornerState)
          readonly property real trMultX: getMultX(launcherPanel.topRightCornerState)
          readonly property real trMultY: getMultY(launcherPanel.topRightCornerState)
          readonly property real blMultX: getMultX(launcherPanel.bottomLeftCornerState)
          readonly property real blMultY: getMultY(launcherPanel.bottomLeftCornerState)
          readonly property real brMultX: getMultX(launcherPanel.bottomRightCornerState)
          readonly property real brMultY: getMultY(launcherPanel.bottomRightCornerState)

          ShapePath {
            strokeWidth: -1
            fillColor: Qt.alpha(AtmoColor.mSurface, AtmoColor.adaptiveOpacity(Settings.data.ui.panelBackgroundOpacity))

            // Offset by radius to account for Shape's extended bounds
            startX: panelShape.radius + panelShape.radius * panelShape.tlMultX
            startY: panelShape.radius

            // Top edge
            PathLine {
              relativeX: panelShape.panelW - panelShape.radius * panelShape.tlMultX - panelShape.radius * panelShape.trMultX
              relativeY: 0
            }
            // Top-right corner
            PathArc {
              relativeX: panelShape.radius * panelShape.trMultX
              relativeY: panelShape.radius * panelShape.trMultY
              radiusX: panelShape.radius
              radiusY: panelShape.radius
              direction: panelShape.getArcDir(panelShape.trMultX, panelShape.trMultY)
            }
            // Right edge
            PathLine {
              relativeX: 0
              relativeY: panelShape.panelH - panelShape.radius * panelShape.trMultY - panelShape.radius * panelShape.brMultY
            }
            // Bottom-right corner
            PathArc {
              relativeX: -panelShape.radius * panelShape.brMultX
              relativeY: panelShape.radius * panelShape.brMultY
              radiusX: panelShape.radius
              radiusY: panelShape.radius
              direction: panelShape.getArcDir(panelShape.brMultX, panelShape.brMultY)
            }
            // Bottom edge
            PathLine {
              relativeX: -(panelShape.panelW - panelShape.radius * panelShape.brMultX - panelShape.radius * panelShape.blMultX)
              relativeY: 0
            }
            // Bottom-left corner
            PathArc {
              relativeX: -panelShape.radius * panelShape.blMultX
              relativeY: -panelShape.radius * panelShape.blMultY
              radiusX: panelShape.radius
              radiusY: panelShape.radius
              direction: panelShape.getArcDir(panelShape.blMultX, panelShape.blMultY)
            }
            // Left edge
            PathLine {
              relativeX: 0
              relativeY: -(panelShape.panelH - panelShape.radius * panelShape.blMultY - panelShape.radius * panelShape.tlMultY)
            }
            // Top-left corner
            PathArc {
              relativeX: panelShape.radius * panelShape.tlMultX
              relativeY: -panelShape.radius * panelShape.tlMultY
              radiusX: panelShape.radius
              radiusY: panelShape.radius
              direction: panelShape.getArcDir(panelShape.tlMultX, panelShape.tlMultY)
            }
          }
        }

        // Border
        Rectangle {
          anchors.fill: parent
          color: "transparent"
          radius: Style.radiusL
          border.color: Style.boxBorderColor
          border.width: Style.borderS
          visible: !launcherPanel.touchingLeft && !launcherPanel.touchingRight && !launcherPanel.touchingTop && !launcherPanel.touchingBottom
        }

        LauncherCore {
          id: launcherCore
          anchors.fill: parent
          screen: windowLoader.modelData
          isOpen: launcherWindow.launcherOpen
          onRequestClose: PanelService.closeOverlayLauncher()
          onRequestCloseImmediately: PanelService.closeOverlayLauncherImmediately()

          Component.onCompleted: PanelService.registerOverlayCore(launcherCore.screen, launcherCore)
          Component.onDestruction: PanelService.unregisterOverlayCore(launcherCore.screen, launcherCore)
        }
      }

      // Preview Panel - positioned as sibling of launcherPanel to avoid shadow bleed
      NDropShadow {
        source: previewBox
        anchors.fill: previewBox
        autoPaddingEnabled: true
        visible: previewBox.visible
        z: previewBox.z - 1
      }

      NBox {
        id: previewBox
        visible: launcherWindow.launcherOpen && launcherWindow.previewShown
        width: launcherWindow.previewPanelWidth
        height: Math.min(Math.round(400 * Style.uiScaleRatio), ViewportGeometry.availableExtent(launcherPanel.height, Style.marginL, Style.marginL, false))
        forceOpaque: true
        x: launcherWindow.previewBefore ? launcherPanel.x - width - launcherWindow.previewGap : launcherPanel.x + launcherPanel.width + launcherWindow.previewGap
        y: {
          var view = launcherCore.resultsView;
          if (!view)
            return launcherPanel.y + Style.marginL;
          var row = launcherCore.isGridView ? Math.floor(launcherCore.selectedIndex / launcherCore.gridColumns) : launcherCore.selectedIndex;
          var gridCellSize = Math.floor((launcherWindow.listPanelWidth - Style.margin2XS - ((launcherCore.targetGridColumns - 1) * Style.marginS)) / launcherCore.targetGridColumns);
          var itemHeight = launcherCore.isGridView ? (gridCellSize + Style.marginXXS) : (launcherCore.entryHeight + (view.spacing || 0));
          var yPos = row * itemHeight - (view.contentY || 0);
          var mapped = view.mapToItem(launcherWindow.contentItem, 0, yPos);
          return Math.max(launcherPanel.y + Style.marginL, Math.min(mapped.y, launcherPanel.y + launcherPanel.height - previewBox.height - Style.marginL));
        }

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
          active: launcherWindow.previewShown
          selection: launcherCore.selection
        }
      }
    }
  }
}
