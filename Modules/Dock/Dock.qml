import QtQuick
import Quickshell
import Quickshell.Wayland
import "../../Helpers/DockLayout.js" as DockLayout
import "../../Helpers/DockModel.js" as DockModel
import qs.Commons
import qs.Services.Compositor
import qs.Services.UI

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
          controller.update();
        }
      }

      // Shared properties between peek and dock windows
      // A dock that doesn't hide reserves its row
      readonly property bool autoHide: DockModel.hides(Settings.data.dock.displayMode)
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
      // One pixel on each side of the background for rounding at fractional scales.
      readonly property int roundingRoom: 1
      readonly property int edgeGap: floatingMargin + roundingRoom
      // What the dock takes from the edge, whatever its icons are doing.
      readonly property int reservedDepth: edgeGap + DockLayout.thickness(iconSize) + roundingRoom
      readonly property real peak: Settings.data.dock.magnification && !isAttachedMode ? Math.max(1, Math.min(2.5, Settings.data.dock.magnificationScale)) : 1
      readonly property int maxWidth: modelData ? modelData.width * 0.8 : 1000
      readonly property int maxHeight: modelData ? modelData.height * 0.8 : 1000

      // Dock position properties
      readonly property string dockPosition: Settings.data.dock.position
      readonly property bool isVertical: dockPosition === "left" || dockPosition === "right"

      // Bar detection and positioning properties
      readonly property bool hasBar: modelData && modelData.name ? BarService.isBarMonitor(modelData.name) : false
      readonly property bool barAtSameEdge: hasBar && Settings.getBarPositionForScreen(modelData?.name) === dockPosition
      readonly property string barPosition: Settings.getBarPositionForScreen(modelData?.name)
      readonly property bool barIsVertical: barPosition === "left" || barPosition === "right"
      readonly property bool barIsFramed: Settings.data.bar.barType === "framed" && hasBar
      readonly property bool barFloating: Settings.data.bar.barType === "floating"
      readonly property real barMarginH: barFloating ? Math.ceil(Settings.data.bar.marginHorizontal) : 0
      readonly property real barMarginV: barFloating ? Math.ceil(Settings.data.bar.marginVertical) : 0
      readonly property int barHeight: Style.getBarHeightForScreen(modelData?.name)
      // How far a bar on the dock's own edge keeps it from the edge of the screen. One
      // that is turned off leaves its place to a dock with a row of its own.
      readonly property real barDepth: barAtSameEdge && (autoHide || BarService.isBarTurnedOn(modelData.name)) ? BarService.barDepth(modelData.name) : 0
      // Whether the compositor places the dock clear of that bar. It does so for two
      // rows, and a bar that reserves none would lie over the dock.
      readonly property bool besideBarRow: !autoHide && BarService.reservesSpace(modelData?.name ?? "")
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
      readonly property int dockItemCount: controller.entries.length
      readonly property bool indicatorVisible: showDockIndicator && dockIndicatorLength > 0
      readonly property int dockIndicatorLength: {
        if (dockItemCount <= 0)
          return 0;
        const kinds = controller.entries.map(entry => entry.kind), limit = isVertical ? maxHeight : maxWidth;
        return Math.min(limit, DockLayout.dockLength(kinds, DockLayout.fitIconSize(iconSize, kinds, limit, peak, Style.marginS), Style.marginS));
      }

      DockController {
        id: controller
        screen: root.modelData
      }

      // Everything that keeps the dock open: the pointer on it or on the strip
      // that reveals it, an open menu, an icon being dragged.
      readonly property var dockView: dockWindowLoader.item?.view ?? null
      readonly property bool stripHovered: stripLoader.item?.hovered ?? false
      readonly property bool held: stripHovered || (dockView?.hovered ?? false) || (dockView?.dragging ?? false) || controller.menuOpen
      // Not bound to the mode, which only sets where they start: from then on the
      // dock hides and shows by its timers and by what holds it.
      property bool hidden: true
      // Whether it has a surface: stays true while the dock slides away
      property bool dockShown: false
      Component.onCompleted: {
        hidden = autoHide;
        dockShown = !autoHide;
      }

      onHeldChanged: {
        if (!autoHide || isAttachedMode)
          return;
        if (held) {
          hideTimer.stop();
          if (hidden)
            showTimer.restart();
        } else {
          showTimer.stop();
          if (!hidden)
            hideTimer.restart();
        }
      }

      // The attached dock is a panel. It closes itself once nothing holds it.
      onStripHoveredChanged: {
        const panel = isAttachedMode ? getStaticDockPanel() : null;
        if (!panel)
          return;
        panel.stripHovered = stripHovered;
        if (stripHovered && dockItemCount > 0 && !panel.isPanelOpen)
          panel.open();
      }

      function getStaticDockPanel() {
        return PanelService.getPanel("staticDockPanel", modelData, false);
      }

      // The part of the screen edge that is the dock's: the strip while it is
      // hidden, and what is shown of it. Edge scrolling keeps the rest.
      readonly property var stripRect: stripLoader.item?.revealRect ?? null
      readonly property var shownRect: !hidden ? dockWindowLoader.item?.screenRect ?? null : null
      readonly property var ownedRect: DockLayout.unitedRect(stripRect, shownRect)
      function publishOwnedRect() {
        const name = modelData?.name ?? "";
        if (ownedRect)
          DockGeometryService.publishReveal(root, name, ownedRect);
        else
          DockGeometryService.removeReveal(root, name);
      }
      onOwnedRectChanged: publishOwnedRect()
      Component.onDestruction: DockGeometryService.removeReveal(root, modelData?.name ?? "")

      // Takes the surface away once the dock has slid out
      Timer {
        id: concealTimer
        interval: hideAnimationDuration + 50 // Add small buffer
        onTriggered: {
          if (hidden && autoHide)
            dockShown = false;
        }
      }

      Timer {
        id: hideTimer
        interval: hideDelay
        onTriggered: {
          hidden = true;
          concealTimer.restart();
        }
      }

      Timer {
        id: showTimer
        interval: showDelay
        onTriggered: {
          dockShown = true; // Load the dock first, then let it slide in
          hidden = false;
          concealTimer.stop();
        }
      }

      // Watch for autoHide setting changes
      onAutoHideChanged: {
        if (!autoHide) {
          hidden = false;
          dockShown = true;
          hideTimer.stop();
          showTimer.stop();
          concealTimer.stop();
        } else if (!held) {
          hidden = true;
          concealTimer.restart(); // After the animation
        }
      }

      // The compositor hands out rows in the order of the surfaces, from the edge on.
      // After a new one of the bar the dock needs a new surface too, or it would take
      // the bar's place.
      property bool replacing: false
      Connections {
        target: BarService
        function onRowPlaced(screenName) {
          if (!autoHide && screenName === modelData?.name) {
            replacing = true;
            replaceTimer.restart();
          }
        }
      }
      Timer {
        id: replaceTimer
        interval: 0
        onTriggered: replacing = false
      }

      // PEEK WINDOW — only needed when dock can auto-hide or is in attached mode
      Loader {
        id: stripLoader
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
          // Reaches over the bottom and the right edge, like the dock's own surface
          readonly property int overlap: dockPosition === "bottom" || dockPosition === "right" ? 1 : 0
          margins.bottom: isVertical ? 0 : -overlap
          margins.right: isVertical ? -overlap : 0
          implicitHeight: isVertical ? peekEdgeLength : peekThickness + overlap
          implicitWidth: isVertical ? peekThickness + overlap : peekEdgeLength

          readonly property bool hovered: peekArea.containsMouse
          readonly property var revealRect: ({
                                               x: dockPosition === "right" ? screen.width - peekThickness : margins.left,
                                               y: dockPosition === "bottom" ? screen.height - peekThickness : margins.top,
                                               width: isVertical ? peekThickness : width,
                                               height: isVertical ? height : peekThickness
                                             })

          // Where the dock is shown the pointer is the dock's, up to the edge.
          // Beside a short dock the strip still holds it open.
          mask: Region {
            width: peekWindow.width
            height: peekWindow.height
            Region {
              intersection: Intersection.Subtract
              x: (root.shownRect?.x ?? 0) - peekWindow.revealRect.x
              y: (root.shownRect?.y ?? 0) - peekWindow.revealRect.y
              width: root.shownRect?.width ?? 0
              height: root.shownRect?.height ?? 0
            }
          }

          MouseArea {
            id: peekArea
            anchors.fill: parent
            hoverEnabled: true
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

      Loader {
        id: dockWindowLoader
        active: Settings.data.dock.enabled && !isAttachedMode && barSettled && modelData && (Settings.data.dock.monitors.length === 0 || Settings.data.dock.monitors.includes(modelData.name)) && dockItemCount > 0
        // A hidden dock is loaded as well, so that it comes back with every icon in
        // place. That can take its time, unless the dock is wanted now.
        asynchronous: !dockShown

        // Spans the whole edge, so neither its icons nor the pointer resize it.
        sourceComponent: PanelWindow {
          id: dockWindow

          readonly property alias view: dockView

          screen: modelData
          // Pictures load only on a surface. While some are missing a hidden dock has
          // one too: its content is slid out and it takes no input.
          visible: !replacing && (dockShown || !dockView.picturesSettled)

          focusable: false
          color: "transparent"

          WlrLayershell.namespace: "atmosphera-dock-" + (screen?.name || "unknown")
          // -1 ignores what other surfaces reserve. Don't bind exclusionMode as
          // well: setting the zone also sets the mode.
          exclusiveZone: autoHide ? -1 : reservedDepth + overlap

          // How far the surface reaches over the edge it is placed at, so that the
          // screen's last pixels are the dock's. A framed bar keeps a dock with a row
          // of its own off the edge by its frame, and at a fractional scale the screen
          // is a part of a pixel longer than any surface.
          readonly property int overlap: barAtSameEdge ? 0 : 1 + (!autoHide && barIsFramed ? Settings.data.bar.frameThickness : 0)
          readonly property int edgeMargin: (besideBarRow ? 0 : barDepth) - overlap

          anchors.top: isVertical || dockPosition === "top"
          anchors.bottom: isVertical || dockPosition === "bottom"
          anchors.left: !isVertical || dockPosition === "left"
          anchors.right: !isVertical || dockPosition === "right"
          margins.top: dockPosition === "top" ? edgeMargin : 0
          margins.bottom: dockPosition === "bottom" ? edgeMargin : 0
          margins.left: dockPosition === "left" ? edgeMargin : 0
          margins.right: dockPosition === "right" ? edgeMargin : 0
          implicitWidth: isVertical ? DockLayout.surfaceDepth(dockView.depth, dockView.pixelRatio) : 0
          implicitHeight: isVertical ? 0 : DockLayout.surfaceDepth(dockView.depth, dockView.pixelRatio)

          // Slide animation: content slides inside a fixed window, no margin animation.
          readonly property int slideDistance: autoHide ? reservedDepth : 0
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

          // Where the resting dock takes the pointer, in screen coordinates
          readonly property rect screenRect: {
            const rest = dockView.restRect, frame = barIsFramed ? Settings.data.bar.frameThickness : 0;
            const screenLength = isVertical ? screen.height : screen.width, length = isVertical ? height : width;
            const offset = autoHide ? 0 : DockLayout.reservedStart(dockPosition, barAtSameEdge ? "" : hasBar ? barPosition : "", screenLength, length, frame);
            const place = DockLayout.edgeRect(dockPosition, screen.width, screen.height, offset + (isVertical ? rest.y : rest.x), isVertical ? rest.height : rest.width, barDepth - overlap, isVertical ? rest.width : rest.height);
            return Qt.rect(place.x, place.y, place.width, place.height);
          }

          // The dock down to the screen edge, and the hovered icons where they
          // stand out of it. Everything else lets the pointer through.
          readonly property rect inputRect: {
            const background = dockView.backgroundRect;
            const place = DockLayout.edgeRect(dockPosition, width, height, isVertical ? background.y : background.x, isVertical ? background.height : background.width, 0, dockView.edgeGap + dockView.thickness);
            return Qt.rect(place.x, place.y, place.width, place.height);
          }
          mask: Region {
            Region {
              x: Math.round(dockWindow.inputRect.x)
              y: Math.round(dockWindow.inputRect.y)
              width: hidden ? 0 : Math.round(dockWindow.inputRect.width)
              height: hidden ? 0 : Math.round(dockWindow.inputRect.height)
            }
            Region {
              x: Math.round(dockView.hoverBand.x)
              y: Math.round(dockView.hoverBand.y)
              width: hidden ? 0 : Math.round(dockView.hoverBand.width)
              height: hidden ? 0 : Math.round(dockView.hoverBand.height)
            }
          }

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
              x: Math.round(dockView.backgroundRect.x + dockWindow.slideX)
              y: Math.round(dockView.backgroundRect.y + dockWindow.slideY)
              width: Math.round(dockView.backgroundRect.width)
              height: Math.round(dockView.backgroundRect.height)
              radius: Style.radiusL
            }
          }

          DockView {
            id: dockView
            anchors.fill: parent

            // A bar across the end of the edge shortens the span the dock is
            // centered in. The surface of a dock with a row of its own already leaves
            // it out.
            readonly property int barInset: autoHide && hasBar && !barFloating && isVertical !== barIsVertical ? barHeight : 0
            startInset: barPosition === "top" || barPosition === "left" ? barInset : 0
            endInset: barPosition === "bottom" || barPosition === "right" ? barInset : 0

            entries: controller.entries
            activeWindow: controller.activeWindow
            recentWindows: controller.recentWindows
            launcherLook: controller.launcherLook
            // Nothing bounces out of sight
            startingApps: dockShown ? controller.startingApps : []
            position: dockPosition
            wantedIconSize: root.iconSize
            maximumLength: isVertical ? maxHeight : maxWidth
            peak: root.peak
            inlineLabel: Settings.data.ui.tooltipsEnabled
            still: controller.menuOpen
            backgroundOpacity: Style.dockBackgroundOpacity
            edgeGap: root.edgeGap + dockWindow.overlap
            screenScale: CompositorService.getDisplayInfo(root.modelData?.name)?.scale ?? 0
            onActivated: (entry, button, item) => controller.activate(entry, button, item)
            onMenuRequested: (entry, item) => controller.openMenu(entry, item)
            onDockMenuRequested: item => controller.openDockMenu(item)
            onBackgroundPressed: controller.closeMenu()
            onMoveRequested: (entry, target) => controller.move(entry, target)
            onKeepRequested: (entry, target) => controller.keep(entry, target)
            onRemoveRequested: entry => controller.remove(entry)

            transform: Translate {
              x: dockWindow.slideX
              y: dockWindow.slideY
            }
          }
        }
      }
    }
  }
}
