import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import Quickshell.Widgets
import "../../Helpers/DockModel.js" as DockModel
import qs.Commons
import qs.Services.Compositor
import qs.Services.Plugins
import qs.Services.System
import qs.Services.UI
import qs.Widgets

Loader {

  active: Settings.data.dock.enabled
  sourceComponent: Variants {
    model: Quickshell.screens

    delegate: Item {
      id: root

      required property ShellScreen modelData

      // Wait only for a bar that will appear: position "none" never becomes ready.
      // Once seen ready it stays so, or replacing the bar window would rebuild the dock.
      readonly property bool barReadyNow: BarService.isBarReady(modelData?.name ?? "")
      property bool barWasReady: false
      onBarReadyNowChanged: barWasReady = barWasReady || barReadyNow
      readonly property bool barSettled: barWasReady || !BarService.isBarConfigured(modelData?.name ?? "")

      // Update dock apps when window list change
      Connections {
        target: CompositorService
        function onWindowListChanged() {
          root.updateDockApps();
        }
      }

      // Shared properties between peek and dock windows
      readonly property string displayMode: Settings.data.dock.displayMode
      readonly property bool autoHide: displayMode === "auto_hide"
      readonly property bool exclusive: displayMode === "exclusive"
      readonly property bool isAttachedMode: Settings.data.dock.dockType === "attached"
      readonly property int hideDelay: 500
      readonly property int showDelay: 100
      readonly property int hideAnimationDuration: Math.max(0, Math.round(Style.animationFast / (Settings.data.dock.animationSpeed || 1.0)))
      readonly property int showAnimationDuration: Math.max(0, Math.round(Style.animationFast / (Settings.data.dock.animationSpeed || 1.0)))
      readonly property int peekThickness: 1
      readonly property int indicatorThickness: Settings.data.dock.indicatorThickness || 3
      readonly property string indicatorColorKey: Settings.data.dock.indicatorColor || "primary"
      readonly property real indicatorOpacity: Settings.data.dock.indicatorOpacity !== undefined ? Settings.data.dock.indicatorOpacity : 0.6
      readonly property int iconSize: Math.round(12 + 24 * (Settings.data.dock.size ?? 1))
      readonly property int floatingMargin: Settings.data.dock.floatingRatio * Style.marginL
      readonly property int maxWidth: modelData ? modelData.width * 0.8 : 1000
      readonly property int maxHeight: modelData ? modelData.height * 0.8 : 1000

      // Dock position properties
      readonly property string dockPosition: Settings.data.dock.position
      readonly property bool isVertical: dockPosition === "left" || dockPosition === "right"

      // Bar detection and positioning properties
      readonly property bool hasBar: modelData && modelData.name ? (Settings.data.bar.monitors.includes(modelData.name) || (Settings.data.bar.monitors.length === 0)) : false
      readonly property bool barAtSameEdge: hasBar && Settings.getBarPositionForScreen(modelData?.name) === dockPosition
      readonly property string barPosition: Settings.getBarPositionForScreen(modelData?.name)
      readonly property bool barIsVertical: barPosition === "left" || barPosition === "right"
      readonly property bool barIsFramed: Settings.data.bar.barType === "framed" && hasBar
      readonly property bool barFloating: Settings.data.bar.barType === "floating"
      readonly property real barMarginH: barFloating ? Math.ceil(Settings.data.bar.marginHorizontal) : 0
      readonly property real barMarginV: barFloating ? Math.ceil(Settings.data.bar.marginVertical) : 0
      readonly property int barHeight: Style.getBarHeightForScreen(modelData?.name)
      readonly property bool staticPanelOpen: {
        if (!isAttachedMode)
          return false;
        var panel = getStaticDockPanel();
        if (panel && panel.isPanelOpen !== undefined)
          return panel.isPanelOpen;
        return false;
      }
      readonly property int peekEdgeLength: {
        const edgeSize = isVertical ? Math.round(modelData?.height || maxHeight) : Math.round(modelData?.width || maxWidth);
        const minLength = Math.max(1, Math.round(edgeSize * (Settings.data.dock.showDockIndicator ? 0.1 : 0.25)));
        return Math.max(minLength, dockIndicatorLength);
      }
      readonly property int peekCenterOffsetX: {
        if (isVertical)
          return 0;
        const edgeSize = Math.round(modelData?.width || maxWidth);
        if (barIsVertical) {
          if (barPosition === "left") {
            const availableStart = (barIsFramed ? 0 : barMarginH) + barHeight;
            const availableWidth = edgeSize - availableStart - (barIsFramed ? Settings.data.bar.frameThickness : 0);
            return Math.max(0, Math.round(availableStart + (availableWidth - peekEdgeLength) / 2));
          }
          if (barPosition === "right") {
            const availableWidth = edgeSize - (barIsFramed ? 0 : barMarginH) - barHeight - (barIsFramed ? Settings.data.bar.frameThickness : 0);
            return Math.max(0, Math.round((barIsFramed ? Settings.data.bar.frameThickness : 0) + (availableWidth - peekEdgeLength) / 2));
          }
        }
        return Math.max(0, Math.round((edgeSize - peekEdgeLength) / 2));
      }
      readonly property int peekCenterOffsetY: {
        if (!isVertical)
          return 0;
        const edgeSize = Math.round(modelData?.height || maxHeight);
        if (!barIsVertical) {
          if (barPosition === "top") {
            const availableStart = (barIsFramed ? 0 : barMarginV) + barHeight;
            const availableHeight = edgeSize - availableStart - (barIsFramed ? Settings.data.bar.frameThickness : 0);
            return Math.max(0, Math.round(availableStart + (availableHeight - peekEdgeLength) / 2));
          }
          if (barPosition === "bottom") {
            const availableHeight = edgeSize - (barIsFramed ? 0 : barMarginV) - barHeight - (barIsFramed ? Settings.data.bar.frameThickness : 0);
            return Math.max(0, Math.round((barIsFramed ? Settings.data.bar.frameThickness : 0) + (availableHeight - peekEdgeLength) / 2));
          }
        }
        return Math.max(0, Math.round((edgeSize - peekEdgeLength) / 2));
      }
      readonly property bool showDockIndicator: {
        if (!Settings.data.dock.showDockIndicator || (!autoHide && !isAttachedMode) || !hidden)
          return false;
        return !staticPanelOpen;
      }
      readonly property int dockItemCount: DockModel.itemCount(dockApps, Settings.data.dock.showLauncherIcon)
      readonly property bool indicatorVisible: showDockIndicator && dockIndicatorLength > 0
      readonly property int dockIndicatorLength: {
        if (dockItemCount <= 0)
          return 0;
        const spacing = Style.marginS;
        const layoutLength = (iconSize * dockItemCount) + (spacing * Math.max(0, dockItemCount - 1));
        const padded = layoutLength + Style.marginXL;
        return Math.min(padded, isVertical ? maxHeight : maxWidth);
      }

      // Shared state between windows
      property bool dockHovered: false
      property bool anyAppHovered: false
      property bool menuHovered: false
      property bool hidden: autoHide
      property bool peekHovered: false

      // Separate property to control Loader - stays true during animations
      property bool dockLoaded: !autoHide // Start loaded if autoHide is off

      // Track the currently open context menu
      property var currentContextMenu: null

      DockAppModel {
        id: appModel
        screen: root.modelData
      }
      readonly property var dockApps: appModel.rows
      readonly property var groupCycleIndices: appModel.cycleIndices

      // Drag and Drop state for visual feedback
      property int dragSourceIndex: -1
      property int dragTargetIndex: -1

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

      function getStaticDockPanel() {
        return PanelService.getPanel("staticDockPanel", modelData, false);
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

      // Timer to unload dock after hide animation completes
      Timer {
        id: unloadTimer
        interval: hideAnimationDuration + 50 // Add small buffer
        onTriggered: {
          if (hidden && autoHide) {
            dockLoaded = false;
          }
        }
      }

      property alias hideTimer: hideTimer
      property alias showTimer: showTimer
      property alias unloadTimer: unloadTimer

      // Timer for auto-hide delay
      Timer {
        id: hideTimer
        interval: hideDelay
        onTriggered: {
          // do not hide if dragging
          if (root.dragSourceIndex !== -1) {
            return;
          }

          // Force menuHovered to false if no menu is current or visible
          if (!root.currentContextMenu || !root.currentContextMenu.visible) {
            menuHovered = false;
          }
          if (autoHide && !dockHovered && !anyAppHovered && !peekHovered && !menuHovered) {
            if (isAttachedMode) {
              const panel = getStaticDockPanel();
              if (panel && (panel.menuHovered || (panel.currentContextMenu && panel.currentContextMenu.visible))) {
                restart();
                return;
              }
              if (panel && (panel.isDockHovered || panel.dockHovered || panel.anyAppHovered)) {
                restart();
                return;
              }
              if (panel)
                panel.close();
            } else {
              closeAllContextMenus();
            }
            hidden = true;
            unloadTimer.restart(); // Start unload timer when hiding
          } else if (autoHide && !dockHovered && !peekHovered) {
            // Restart timer if menu is closing (handles race condition)
            restart();
          }
        }
      }

      // Timer for show delay
      Timer {
        id: showTimer
        interval: showDelay
        onTriggered: {
          if (autoHide) {
            if (!isAttachedMode) {
              dockLoaded = true; // Load dock immediately
            }
            hidden = false; // Then trigger show animation
            unloadTimer.stop(); // Cancel any pending unload
          }
        }
      }

      // Watch for autoHide setting changes
      onAutoHideChanged: {
        if (!autoHide) {
          hidden = false;
          dockLoaded = true;
          hideTimer.stop();
          showTimer.stop();
          unloadTimer.stop();
        } else {
          hidden = true;
          unloadTimer.restart(); // Schedule unload after animation
        }
      }

      // PEEK WINDOW — only needed when dock can auto-hide or is in attached mode
      Loader {
        active: (autoHide || isAttachedMode) && barSettled && modelData && (Settings.data.dock.monitors.length === 0 || Settings.data.dock.monitors.includes(modelData.name))

        sourceComponent: PanelWindow {
          id: peekWindow

          screen: modelData
          // Dynamic anchors based on dock position
          anchors.top: dockPosition === "top" || isVertical
          anchors.bottom: dockPosition === "bottom"
          anchors.left: dockPosition === "left" || !isVertical
          anchors.right: dockPosition === "right"
          focusable: false
          color: "transparent"

          margins.top: peekCenterOffsetY
          margins.left: peekCenterOffsetX

          WlrLayershell.namespace: "atmosphera-dock-peek-" + (screen?.name || "unknown")
          WlrLayershell.layer: WlrLayer.Overlay
          WlrLayershell.exclusionMode: ExclusionMode.Ignore
          // Larger peek area when bar is at same edge, normal 1px otherwise
          implicitHeight: isVertical ? peekEdgeLength : peekThickness
          implicitWidth: isVertical ? peekThickness : peekEdgeLength

          // Read-only publication of this surface's existing anchor recipe.
          // The peek surface remains the sole owner of reveal geometry/input.
          readonly property var revealRect: ({
                                               x: dockPosition === "right" ? screen.width - width : margins.left,
                                               y: dockPosition === "bottom" ? screen.height - height : margins.top,
                                               width: width,
                                               height: height
                                             })
          readonly property bool publishesReveal: autoHide && visible
          function publishReveal() {
            if (publishesReveal)
              DockGeometryService.publishReveal(peekWindow, screen?.name || "", revealRect);
            else
              DockGeometryService.removeReveal(peekWindow, screen?.name || "");
          }
          onRevealRectChanged: publishReveal()
          onPublishesRevealChanged: publishReveal()
          Component.onCompleted: publishReveal()
          Component.onDestruction: DockGeometryService.removeReveal(peekWindow, screen?.name || "")

          MouseArea {
            id: peekArea
            anchors.fill: parent
            hoverEnabled: true

            onEntered: {
              peekHovered = true;
              if (isAttachedMode) {
                if (dockItemCount <= 0)
                  return;
                const panel = getStaticDockPanel();
                if (panel && !panel.isPanelOpen)
                  panel.open();
                return;
              }
              if (hidden) {
                showTimer.start();
              }
            }

            onExited: {
              peekHovered = false;
              showTimer.stop();
              if (isAttachedMode) {
                // Start hideTimer which checks panel.isDockHovered before closing
                if (!dockHovered && !anyAppHovered && !menuHovered) {
                  hideTimer.restart();
                }
              } else if (!hidden && !dockHovered && !anyAppHovered && !menuHovered) {
                hideTimer.restart();
              }
            }
          }
        }
      }

      // DOCK INDICATOR WINDOW — only needed when dock can auto-hide/attach and indicator is enabled
      Loader {
        active: (autoHide || isAttachedMode) && Settings.data.dock.showDockIndicator && barSettled && modelData && (Settings.data.dock.monitors.length === 0 || Settings.data.dock.monitors.includes(modelData.name))

        sourceComponent: PanelWindow {
          id: dockIndicatorWindow

          screen: modelData
          // Dynamic anchors based on dock position
          anchors.top: dockPosition === "top" || isVertical
          anchors.bottom: dockPosition === "bottom"
          anchors.left: dockPosition === "left" || !isVertical
          anchors.right: dockPosition === "right"
          focusable: false
          color: "transparent"

          margins.top: peekCenterOffsetY
          margins.left: peekCenterOffsetX

          WlrLayershell.namespace: "atmosphera-dock-indicator-" + (screen?.name || "unknown")
          WlrLayershell.layer: WlrLayer.Top
          WlrLayershell.exclusionMode: ExclusionMode.Ignore
          WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
          implicitHeight: isVertical ? peekEdgeLength : indicatorThickness
          implicitWidth: isVertical ? indicatorThickness : peekEdgeLength

          // Hide the window surface when indicator is not visible, so the compositor
          // can skip compositing this layer-shell surface entirely (saves GPU on NVIDIA)
          visible: indicatorRect.opacity > 0 || indicatorVisible

          Rectangle {
            id: indicatorRect
            anchors.fill: parent
            radius: indicatorThickness
            color: Qt.alpha(AtmoColor.resolveColorKey(indicatorColorKey), indicatorOpacity)
            opacity: indicatorVisible ? 1 : 0

            Behavior on opacity {
              NumberAnimation {
                duration: Style.animationNormal
                easing.type: Easing.InOutQuad
              }
            }
          }
        }
      }

      // Force dock reload when position changes to fix anchor/layout issues
      // Force dock reload when position/mode changes to fix anchor/layout issues
      property bool _reloading: false
      function handleReload() {
        if (!autoHide && dockLoaded && !_reloading) {
          _reloading = true;
          // Brief unload/reload cycle to reset layout
          Qt.callLater(() => {
            dockLoaded = false;
            Qt.callLater(() => {
              dockLoaded = true;
              _reloading = false;
            });
          });
        }
      }

      onDockPositionChanged: handleReload()
      onExclusiveChanged: handleReload()

      Loader {
        id: dockWindowLoader
        active: Settings.data.dock.enabled && !isAttachedMode && barSettled && modelData && (Settings.data.dock.monitors.length === 0 || Settings.data.dock.monitors.includes(modelData.name)) && dockLoaded && dockItemCount > 0

        sourceComponent: PanelWindow {
          id: dockWindow

          screen: modelData

          focusable: false
          color: "transparent"

          WlrLayershell.namespace: "atmosphera-dock-" + (screen?.name || "unknown")
          WlrLayershell.exclusionMode: exclusive ? ExclusionMode.Auto : ExclusionMode.Ignore

          // Slide animation: content slides inside a fixed window, no margin animation.
          // Only reserve extra space for sliding when auto-hide is enabled
          property int slideDistance: autoHide ? ((isVertical ? dockContainerWrapper.contentWidth : dockContainerWrapper.contentHeight) + floatingMargin + 10) : 0
          property real slideOffset: hidden ? slideDistance : 0

          Behavior on slideOffset {
            NumberAnimation {
              duration: hidden ? hideAnimationDuration : showAnimationDuration
              easing.type: hidden ? Easing.InCubic : Easing.OutCubic
            }
          }

          // Signed slide: positive pushes content toward its edge (off-screen)
          readonly property real slideX: dockPosition === "left" ? -slideOffset : dockPosition === "right" ? slideOffset : 0
          readonly property real slideY: dockPosition === "top" ? -slideOffset : dockPosition === "bottom" ? slideOffset : 0

          // Blur behind dock — offset by slide so it follows the content
          // qmllint disable missing-type
          // BackgroundEffect.blurRegion is typed as PendingRegion in Quickshell's
          // qmltypes, but only exported as `Region` — qmllint can't resolve the
          // C++ name across the export boundary.
          BackgroundEffect.blurRegion: Settings.data.general.enableBlurBehind ? dockBlurRegion : null
          // qmllint enable missing-type
          Region {
            id: dockBlurRegion
            Region {
              x: Math.round(dockContainerWrapper.x + dockContent.dockContainer.x + dockWindow.slideX)
              y: Math.round(dockContainerWrapper.y + dockContent.dockContainer.y + dockWindow.slideY)
              width: Math.round(dockContent.dockContainer.width)
              height: Math.round(dockContent.dockContainer.height)
              radius: Style.radiusL
            }
          }

          // Window sized to fit content + slide distance so content can slide off-edge.
          // When auto-hide is disabled, slideDistance is 0 so the window (and thus
          // the exclusion zone) matches the dock content size.
          implicitWidth: dockContainerWrapper.width + (isVertical ? slideDistance : 0)
          implicitHeight: dockContainerWrapper.height + (!isVertical ? slideDistance : 0)

          // Position based on dock setting
          anchors.top: dockPosition === "top"
          anchors.bottom: dockPosition === "bottom"
          anchors.left: dockPosition === "left"
          anchors.right: dockPosition === "right"

          // Static margins — no animation, window stays put
          margins.top: dockPosition === "top" ? (barAtSameEdge && !exclusive ? barHeight + (barFloating ? Settings.data.bar.marginVertical : 0) + floatingMargin : floatingMargin) : 0
          margins.bottom: dockPosition === "bottom" ? (barAtSameEdge && !exclusive ? barHeight + (barFloating ? Settings.data.bar.marginVertical : 0) + floatingMargin : floatingMargin) : 0
          margins.left: dockPosition === "left" ? (barAtSameEdge && !exclusive ? barHeight + (barFloating ? Settings.data.bar.marginHorizontal : 0) + floatingMargin : floatingMargin) : 0
          margins.right: dockPosition === "right" ? (barAtSameEdge && !exclusive ? barHeight + (barFloating ? Settings.data.bar.marginHorizontal : 0) + floatingMargin : floatingMargin) : 0

          // Container wrapper for animations
          Item {
            id: dockContainerWrapper

            // Helper properties for orthogonal bar detection
            readonly property string screenBarPosition: Settings.getBarPositionForScreen(modelData?.name)
            readonly property bool barOnLeft: hasBar && screenBarPosition === "left" && !barFloating
            readonly property bool barOnRight: hasBar && screenBarPosition === "right" && !barFloating
            readonly property bool barOnTop: hasBar && screenBarPosition === "top" && !barFloating
            readonly property bool barOnBottom: hasBar && screenBarPosition === "bottom" && !barFloating

            // Calculate padding needed to shift center to match exclusive mode
            readonly property int extraTop: (isVertical && !exclusive && barOnTop) ? barHeight : 0
            readonly property int extraBottom: (isVertical && !exclusive && barOnBottom) ? barHeight : 0
            readonly property int extraLeft: (!isVertical && !exclusive && barOnLeft) ? barHeight : 0
            readonly property int extraRight: (!isVertical && !exclusive && barOnRight) ? barHeight : 0

            // Expose content size for window sizing (before slide padding)
            readonly property int contentWidth: dockContent.dockContainer.width + extraLeft + extraRight + 2
            readonly property int contentHeight: dockContent.dockContainer.height + extraTop + extraBottom + 2

            // Add +2 buffer for fractional scaling issues
            width: contentWidth
            height: contentHeight

            anchors.horizontalCenter: isVertical ? undefined : parent.horizontalCenter
            anchors.verticalCenter: isVertical ? parent.verticalCenter : undefined

            anchors.top: dockPosition === "top" ? parent.top : undefined
            anchors.bottom: dockPosition === "bottom" ? parent.bottom : undefined
            anchors.left: dockPosition === "left" ? parent.left : undefined
            anchors.right: dockPosition === "right" ? parent.right : undefined

            // Slide content inside the fixed window
            transform: Translate {
              x: dockWindow.slideX
              y: dockWindow.slideY
            }

            // Enable layer caching to reduce GPU usage from continuous animations
            layer.enabled: true

            DockContent {
              id: dockContent
              anchors.fill: parent
              dockRoot: root
              tooltipApi: dockFeedback
              extraTop: dockContainerWrapper.extraTop
              extraBottom: dockContainerWrapper.extraBottom
              extraLeft: dockContainerWrapper.extraLeft
              extraRight: dockContainerWrapper.extraRight
            }

            PluginViewFeedback {
              id: dockFeedback
              view: dockContent
              api: dockWindow
              screen: root.modelData
              available: dockWindow.visible && !root.hidden
            }
          }
        }
      }
    }
  }
}
