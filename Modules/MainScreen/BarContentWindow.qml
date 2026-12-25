pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.Commons
import qs.Modules.Bar
import qs.Services.UI

/**
* BarContentWindow - Separate transparent PanelWindow for bar content
*
* This window contains only the bar widgets (content), while the background
* is rendered in MainScreen's unified Shape system. This separation prevents
* fullscreen redraws when bar widgets redraw.
*
* This component should be instantiated once per screen by AllScreens.qml
*/
PanelWindow {
  id: barWindow

  // Note: screen property is inherited from PanelWindow and should be set by parent
  color: "transparent" // Transparent - background is in MainScreen below

  // Window invisible when auto-hidden (blocks input) or toggled off via IPC.
  // windowVisible stays true briefly after isHidden to allow fade-out animation.
  property bool windowVisible: !isHidden
  visible: contentLoaded && windowVisible && allowed
  // Given by the owner. Reading this window's screen here would be a binding loop,
  // because showing the window announces its screen again.
  property bool allowed: true

  Component.onCompleted: {
    Logger.d("BarContentWindow", "Bar content window created for screen:", barWindow.screen?.name);
    updateBarToken();
    if (!isHidden)
      contentLoaded = true;
  }
  Component.onDestruction: BarService.unregisterBarContentWindow(barToken)
  onScreenChanged: updateBarToken()

  // Identifies this window's bar to BarService; 0 until it is registered.
  property int barToken: 0
  readonly property var barState: BarService.barState(barToken)

  function updateBarToken(): void {
    const token = BarService.registerBarContentWindow(barWindow);
    if (token === barToken)
      return;
    hideTimer.stop();
    showTimer.stop();
    barToken = token;
    // A bar that starts hidden loads no content yet, so nothing else would
    // tell the dock that it can go ahead.
    if (BarService.barState(token)?.hidden)
      BarService.setBarReady(token);
  }

  // Wayland layer configuration
  WlrLayershell.namespace: "atmosphera-bar-content-" + (barWindow.screen?.name || "unknown")
  WlrLayershell.layer: WlrLayer.Top
  WlrLayershell.exclusionMode: ExclusionMode.Ignore // Don't reserve space - BarExclusionZone in MainScreen handles that

  // Position and size to match bar location (per-screen)
  readonly property string barPosition: Settings.getBarPositionForScreen(barWindow.screen?.name)
  readonly property bool barIsVertical: barPosition === "left" || barPosition === "right"
  readonly property bool isFramed: Settings.data.bar.barType === "framed"
  readonly property real frameThickness: Settings.data.bar.frameThickness ?? 12
  readonly property bool barFloating: Settings.data.bar.barType === "floating"
  readonly property real barMarginH: Math.ceil(barFloating ? Settings.data.bar.marginHorizontal : 0)
  readonly property real barMarginV: Math.ceil(barFloating ? Settings.data.bar.marginVertical : 0)
  readonly property real barHeight: Style.getBarHeightForScreen(barWindow.screen?.name)
  readonly property QtObject widgetLayout: (barLoader.item as LoadedBar)?.widgetLayout ?? null

  // Auto-hide properties
  readonly property bool autoHide: Settings.getBarDisplayModeForScreen(barWindow.screen?.name) === "auto_hide"
  readonly property int hideDelay: Settings.data.bar.autoHideDelay || 500
  readonly property int showDelay: Settings.data.bar.autoShowDelay || 100
  readonly property bool isHidden: barState?.hidden ?? autoHide

  // Hover tracking
  property bool barHovered: false

  // Check if any panel is open on this screen
  readonly property bool panelOpen: PanelService.openedPanel !== null

  // Timer for delayed hide
  Timer {
    id: hideTimer
    property int token: 0
    interval: barWindow.hideDelay
    onTriggered: {
      if (barWindow.autoHide && !barWindow.barHovered && !barWindow.panelOpen && !BarService.popupOpen) {
        BarService.setBarHidden(token, true);
      }
    }
  }

  // Timer for delayed show
  Timer {
    id: showTimer
    property int token: 0
    interval: barWindow.showDelay
    onTriggered: {
      // Only show if still hovered (via trigger zone or bar itself)
      if (barWindow.autoHide && BarService.barState(token)?.hovered)
        BarService.setBarHidden(token, false);
    }
  }

  // Each delayed request belongs to the bar it was made for.
  function requestHide(): void {
    hideTimer.token = barToken;
    hideTimer.restart();
  }
  function requestShow(): void {
    showTimer.token = barToken;
    showTimer.restart();
  }

  // React to hover reported by this bar or its trigger zone
  Connections {
    target: BarService
    function onBarHoverStateChanged(token, hovered) {
      if (token === barWindow.barToken && barWindow.autoHide) {
        if (hovered) {
          hideTimer.stop();
          // If bar is already visible, no need to delay
          if (!barWindow.isHidden) {
            showTimer.stop();
          } else {
            // Bar is hidden, use show delay
            barWindow.requestShow();
          }
        } else if (!barWindow.barHovered && !barWindow.panelOpen) {
          showTimer.stop();
          barWindow.requestHide();
        }
      }
    }
  }

  // Don't hide when panel is open
  onPanelOpenChanged: {
    if (panelOpen && autoHide) {
      hideTimer.stop();
      BarService.setBarHidden(barToken, false);
    } else if (!panelOpen && autoHide && !barHovered) {
      requestHide();
    }
  }

  // React to popup menu closing
  Connections {
    target: BarService
    function onPopupOpenChanged() {
      if (!BarService.popupOpen && barWindow.autoHide && !barWindow.barHovered && !barWindow.panelOpen) {
        barWindow.requestHide();
      }
    }
  }

  // BarService decides visibility when the display mode changes; delays
  // requested under the old mode no longer apply.
  onAutoHideChanged: {
    hideTimer.stop();
    showTimer.stop();
  }

  // Anchor to the bar's edge
  anchors {
    top: barPosition === "top" || barIsVertical
    bottom: barPosition === "bottom" || barIsVertical
    left: barPosition === "left" || !barIsVertical
    right: barPosition === "right" || !barIsVertical
  }

  // Content stays loaded once initialized — never unloaded during auto-hide.
  // Destroying and recreating widgets on every hide/show cycle caused nested
  // QML incubation crashes (SIGSEGV in QV4::Object::insertMember) because
  // async widget Loaders complete during incubateFor() and their onLoaded
  // handlers trigger signal cascades mid-incubation.
  // The bar is hidden via opacity + window visibility instead.
  property bool contentLoaded: false

  // Delay window hide to allow fade-out animation to complete
  Timer {
    id: windowHideTimer
    interval: Style.animationFast
    onTriggered: {
      if (barWindow.isHidden)
        barWindow.windowVisible = false;
    }
  }

  onIsHiddenChanged: {
    if (isHidden) {
      // Delay window hide so fade-out is visible
      windowHideTimer.restart();
    } else {
      windowHideTimer.stop();
      // A delay from before the bar was hidden says nothing about showing it again
      hideTimer.stop();
      windowVisible = true;
      if (!contentLoaded)
        contentLoaded = true;
    }
  }

  onAllowedChanged: {
    if (allowed && !isHidden && !contentLoaded)
      contentLoaded = true;
  }

  // Handle floating margins and framed mode offsets
  margins {
    top: (barPosition === "top") ? barMarginV : (isFramed ? frameThickness : barMarginV)
    bottom: (barPosition === "bottom") ? barMarginV : (isFramed ? frameThickness : barMarginV)
    left: (barPosition === "left") ? barMarginH : (isFramed ? frameThickness : barMarginH)
    right: (barPosition === "right") ? barMarginH : (isFramed ? frameThickness : barMarginH)
  }

  // Set a tight window size
  implicitWidth: barIsVertical ? barHeight : barWindow.screen.width
  implicitHeight: barIsVertical ? barWindow.screen.height : barHeight

  readonly property point screenOrigin: Qt.point(barPosition === "right" ? screen.width - width - margins.right : margins.left, barPosition === "bottom" ? screen.height - height - margins.bottom : margins.top)

  // The bar has its own surface above MainScreen. Observe its part of the same
  // screen-local zones as well, so its outer row works without an input overlay.
  ScreenZoneSensors {
    observationItem: barWindow.contentItem
    originX: barWindow.screenOrigin.x
    originY: barWindow.screenOrigin.y
    zones: ScreenZonesService.edgeZonesForScreen(barWindow.screen?.name || "")
    active: EdgeScrollService.enabled && barWindow.visible
    includeInputRegions: false
    onZoneEntered: (zone, buttons, source) => ScreenZonesService.enter(zone, buttons, source)
    onZoneLeft: (key, source) => ScreenZonesService.leave(key, source)
    onButtonsChanged: buttons => ScreenZonesService.buttonsChanged(buttons)
  }

  // Bar content loader - loaded once, stays active for lifetime
  Loader {
    id: barLoader
    anchors.fill: parent
    active: barWindow.contentLoaded

    sourceComponent: LoadedBar {}
  }

  component LoadedBar: Item {
    anchors.fill: parent
    readonly property alias widgetLayout: barContent.widgetLayout

    // Fade animation
    opacity: barWindow.isHidden ? 0 : 1

    Behavior on opacity {
      enabled: barWindow.autoHide
      NumberAnimation {
        duration: Style.animationFast
        easing.type: Easing.OutQuad
      }
    }

    Bar {
      id: barContent
      anchors.fill: parent
      screen: barWindow.screen
      barToken: barWindow.barToken
      screenOrigin: barWindow.screenOrigin

      // Hover detection using HoverHandler (doesn't block child hover events)
      HoverHandler {
        id: hoverHandler

        onHoveredChanged: {
          if (hovered) {
            barWindow.barHovered = true;
            BarService.setBarHovered(barWindow.barToken, true);
            if (barWindow.autoHide) {
              hideTimer.stop();
              barWindow.requestShow();
            }
          } else {
            // Skip if already hidden (being destroyed)
            if (barWindow.isHidden)
              return;
            barWindow.barHovered = false;
            BarService.setBarHovered(barWindow.barToken, false);
            if (barWindow.autoHide && !barWindow.panelOpen) {
              showTimer.stop();
              barWindow.requestHide();
            }
          }
        }
      }
    }
  }
}
