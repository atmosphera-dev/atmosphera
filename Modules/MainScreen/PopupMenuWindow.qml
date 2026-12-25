import QtQuick
import Quickshell
import Quickshell.Wayland
import "../../Helpers/PopupAnchorGeometry.js" as PopupAnchorGeometry
import qs.Commons
import qs.Services.Compositor
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

// Generic full-shellScreen popup window for menus and context menus
// This is a top-level PanelWindow (sibling to MainScreen, not nested inside it)
// Provides click-outside-to-close functionality for any popup content
// Loads TrayMenu by default but can show context menus via showContextMenu()
PanelWindow {
  id: root

  required property ShellScreen shellScreen
  screen: shellScreen
  property bool legacyAvailable: true
  property string windowType: "popupmenu"  // Used for namespace and registration
  property int presentationGeneration: 0
  property int _contentGeneration: 0
  property bool _closing: false
  // Keeps auto-hidden bars shown while this window presents content; 0 if none
  property int _barDemand: 0

  function retainBar(): void {
    if (!_barDemand)
      _barDemand = BarService.acquirePopupDemand();
  }

  function releaseBar(): void {
    const demand = _barDemand;
    _barDemand = 0;
    if (demand)
      BarService.releasePopupDemand(demand);
  }

  onVisibleChanged: {
    presentationGeneration++;
    if (!visible && !_closing)
      close();
  }
  onClosed: close()
  function requestPresentation() {
    return ++presentationGeneration;
  }

  // The host observes whichever menu/dialog it currently presents. A typed
  // reference also becomes null when externally owned content is destroyed.
  property QtObject popupContentItem: null
  onPopupContentItemChanged: {
    _contentGeneration++;
    if (!popupContentItem && visible && !_closing)
      close();
  }

  Connections {
    target: root.popupContentItem
    enabled: !root._closing
    ignoreUnknownSignals: true
    function onVisibleChanged() {
      if (root.popupContentItem && !root.popupContentItem.visible)
        root.close();
    }
    function onClosed() {
      root.close();
    }
    function onPresentationClosed() {
      root.close();
    }
    function onPresentationInvalidated() {
      root.close();
    }
  }

  // Expose the trayMenu Loader directly (for backward compatibility)
  readonly property alias trayMenuLoader: trayMenuLoader

  // Dynamic context menu callback for items in other windows (e.g., desktop widgets)
  property var dynamicMenuCallback: null

  anchors.top: true
  anchors.left: true
  anchors.right: true
  anchors.bottom: true
  visible: false
  color: "transparent"

  // Use Top layer for proper event handling, but on labwc use Bottom
  // to avoid stealing input from popups while still catching outside clicks.
  // However, when a dialog is open, always use Top so dialogs appear above apps.
  WlrLayershell.layer: (CompositorService.isLabwc && !hasDialog) ? WlrLayer.Bottom : WlrLayer.Top
  WlrLayershell.keyboardFocus: hasDialog ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None
  WlrLayershell.namespace: "atmosphera-" + windowType + "-" + (shellScreen?.name || "unknown")
  WlrLayershell.exclusionMode: ExclusionMode.Ignore

  // Track if a dialog is currently open (needed for keyboard focus)
  property bool hasDialog: false

  // Register with PanelService so widgets can find this window
  Component.onCompleted: {
    objectName = "popupMenuWindow-" + (shellScreen?.name || "unknown");
    PanelService.registerPopupMenuWindow(shellScreen, root);
  }

  Component.onDestruction: {
    releaseBar();
    PanelService.unregisterPopupMenuWindow(shellScreen, root);
  }

  // Load TrayMenu as the default content
  Loader {
    id: trayMenuLoader
    active: root.legacyAvailable
    source: Quickshell.shellDir + "/Modules/Bar/Extras/TrayMenu.qml"
    onLoaded: {
      if (item) {
        item.shellScreen = root.shellScreen;
      }
    }
  }

  // An owned request snapshots its screen-local placement and its live view.
  // The target guard also fences reused delegates at unchanged coordinates.
  QtObject {
    id: pluginRequest
    property PluginViewPresentation host: null
    property QtObject api: null
    property Item view: null
    property Item source: null
    property Item target: null
    property var localRect: null
    readonly property bool isPointAnchor: !!localRect && (localRect.width === 0 || localRect.height === 0)
    property rect targetRect
    property rect workArea
    property rect barRect
    property string barEdge
    property var key: null
    property var callback: null
    property bool invalidated: false
    readonly property bool current: !!host && host.view === view && host.screen === root.shellScreen && key === host.placementKey && host.accepts(api, source) && !!target?.visible && host.contains(target, view) && PopupAnchorGeometry.isAnchorRectCurrent(targetRect, host.anchorRect(target, localRect), barRect, workArea, barEdge !== "none", isPointAnchor)
                                    && host.workArea === workArea && host.barRect === barRect && host.barEdge === barEdge && pluginAnchor.valid
    onCurrentChanged: {
      if (current || invalidated || root._closing || root.popupContentItem !== pluginMenu)
        return;
      // Revoke dispatch now; closing here would clear inputs of this binding
      // while it is still evaluating. Only end the presentation we revoked.
      invalidated = true;
      const contentGeneration = root._contentGeneration;
      Qt.callLater(function () {
        if (root.popupContentItem === pluginMenu && root._contentGeneration === contentGeneration)
          root.close();
      });
    }
    function clear() {
      pluginAnchor.cancel();
      callback = null;
      host = null;
      api = null;
      view = null;
      source = null;
      target = null;
      localRect = null;
      key = null;
      pluginMenu.model = [];
    }
  }

  NPresentationAnchor {
    id: pluginAnchor
  }

  Item {
    id: pluginOrigin
  }

  NPopupContextMenu {
    id: pluginMenu
    shellScreen: root.shellScreen
    anchorItem: pluginOrigin
    maxWidth: Math.max(1, pluginRequest.workArea.width - Style.margin2M)
    maxHeight: Math.max(1, pluginRequest.workArea.height - Style.margin2M)
    anchor.rect.x: {
      const target = pluginRequest.targetRect;
      const edge = pluginRequest.barEdge;
      const bar = pluginRequest.barRect;
      const bounds = pluginRequest.workArea;
      const left = bounds.x + Style.marginM;
      const right = bounds.x + bounds.width - Style.marginM - implicitWidth;
      const x = edge === "left" ? bar.x + bar.width + Style.marginM : edge === "right" ? bar.x - implicitWidth - Style.marginM : target.x + (target.width - implicitWidth) / 2;
      return Math.max(left, Math.min(right, x));
    }
    anchor.rect.y: {
      const target = pluginRequest.targetRect;
      const edge = pluginRequest.barEdge;
      const bar = pluginRequest.barRect;
      const bounds = pluginRequest.workArea;
      const top = bounds.y + Style.marginM;
      const bottom = bounds.y + bounds.height - Style.marginM;
      let y = target.y + (target.height - implicitHeight) / 2;
      if (edge === "top")
        y = bar.y + bar.height + Style.marginS;
      else if (edge === "bottom")
        y = bar.y - implicitHeight - Style.marginS;
      else if (edge === "none")
        y = target.y + target.height + Style.marginS + implicitHeight <= bottom ? target.y + target.height + Style.marginS : target.y - implicitHeight - Style.marginS;
      return Math.max(top, Math.min(bottom - implicitHeight, y));
    }
    onTriggered: (action, row) => {
      const callback = pluginRequest.current && !pluginRequest.invalidated ? pluginRequest.callback : null;
      if (root.popupContentItem === pluginMenu && root.close() && callback)
        callback(action, row);
    }
  }

  function ownsPluginMenu(host: PluginViewPresentation): bool {
    return visible && popupContentItem === pluginMenu && pluginRequest.host === host;
  }

  function showPluginMenu(host, api, source, target, localRect, rows, generation, minWidth, callback) {
    if (generation !== presentationGeneration || popupContentItem)
      return false;
    pluginRequest.invalidated = false;
    pluginRequest.api = api;
    pluginRequest.view = host.view;
    pluginRequest.source = source;
    pluginRequest.target = target;
    pluginRequest.localRect = localRect;
    pluginRequest.targetRect = host.anchorRect(target, localRect);
    pluginRequest.workArea = host.workArea;
    pluginRequest.barRect = host.barRect;
    pluginRequest.barEdge = host.barEdge;
    pluginRequest.key = host.placementKey;
    pluginAnchor.request(target, undefined, source);
    pluginRequest.host = host;
    if (!pluginRequest.current) {
      pluginRequest.clear();
      return false;
    }
    pluginRequest.callback = callback;
    pluginMenu.minWidth = minWidth;
    pluginMenu.model = rows;
    pluginMenu.calculateWidth();
    popupContentItem = pluginMenu;
    pluginMenu.visible = true;
    open();
    return true;
  }

  // Dynamic context menu - created as child of this window (Top layer) so input works correctly
  // Used for items in other windows like desktop widgets (bottom layer)
  NPopupContextMenu {
    id: dynamicMenu
    visible: false
    shellScreen: root.shellScreen
    minWidth: 180

    onTriggered: (action, item) => {
      if (root.dynamicMenuCallback) {
        // Callback returns true if it will handle closing (e.g., opening a dialog)
        var handled = root.dynamicMenuCallback(action);
        if (!handled) {
          root.close();
        }
      } else {
        root.close();
      }
    }
  }

  function open() {
    if (!popupContentItem)
      popupContentItem = trayMenuLoader.item;
    visible = true;
    if (popupContentItem)
      retainBar();
  }

  // Adopt the actual menu, including caller-supplied tray/context menus.
  function showContextMenu(menu) {
    if (!menu || !close())
      return false;
    popupContentItem = menu;
    open();
    return true;
  }

  // Dialog callers prepare/open their content; this window owns its lifetime
  // as a presentation and observes closure just as it does for hosted menus.
  function showDialog(dialog, generation) {
    // Asynchronous component construction may finish after a newer request.
    if (!dialog || (generation !== undefined && generation !== presentationGeneration) || !close())
      return false;
    popupContentItem = dialog;
    hasDialog = true;
    open();
    return true;
  }

  // Show a dynamic context menu with model and callback at shellScreen coordinates
  // Used for items in other window layers (e.g., desktop widgets in bottom layer)
  function showDynamicContextMenu(model, screenX, screenY, callback) {
    if (!close())
      return false;
    dynamicMenu.model = model;
    dynamicMenuCallback = callback;

    // Use the anchor point item for positioning at absolute coordinates
    dynamicMenu.anchorItem = anchorPoint;
    anchorPoint.x = screenX;
    anchorPoint.y = screenY;

    popupContentItem = dynamicMenu;
    dynamicMenu.visible = true;
    open();
    return true;
  }

  // Invisible anchor point for dynamic menu positioning
  Item {
    id: anchorPoint
    width: 1
    height: 1
  }

  // End the menu presentation; a dialog handoff explicitly adopts its content.
  function hideDynamicMenu() {
    dynamicMenu.close();
  }

  function close() {
    if (_closing)
      return false;
    _closing = true;
    const content = popupContentItem;
    // A guarded child owns permission to end its presentation. Keep its host,
    // bindings and callback dependencies until it actually accepts closure.
    if (content && typeof content.requestClose === "function") {
      const accepted = content.requestClose();
      if (accepted !== true) {
        visible = true;
        retainBar();
        _closing = false;
        // Hiding the native window also hides its Qt Popup surface. Restore
        // that presentation after the window's visibility transition settles.
        const contentGeneration = _contentGeneration;
        Qt.callLater(function () {
          if (root.popupContentItem === content && root._contentGeneration === contentGeneration) {
            root.visible = true;
            if (!content.visible && typeof content.open === "function") {
              content.open();
              content.requestClose();
            }
          }
        });
        return false;
      }
    }
    presentationGeneration++;
    visible = false;
    releaseBar();
    // Detach before asking the child to close: its signals cannot reenter
    // this transition or accidentally close a replacement presentation.
    popupContentItem = null;
    hasDialog = false;
    dynamicMenuCallback = null;
    if (content === pluginMenu)
      pluginRequest.clear();
    if (dynamicMenu !== content)
      dynamicMenu.close();
    _closing = false;
    // All owner state is released before child callbacks can open new content.
    if (content) {
      if (typeof content.hideMenu === "function") {
        content.hideMenu();
      } else if (typeof content.requestClose !== "function" && typeof content.close === "function") {
        content.close();
      }
    }
    // A child close callback may already have adopted a new presentation.
    return popupContentItem === null;
  }

  // Full-shellScreen click catcher - click anywhere outside content closes the window
  MouseArea {
    anchors.fill: parent
    acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
    onClicked: root.close()
  }

  // Container for dialogs that need a full-shellScreen Item parent (e.g., Qt Popup)
  Item {
    id: dialogContainer
    anchors.fill: parent
  }

  // Expose the dialog container for external use
  readonly property alias dialogParent: dialogContainer
}
