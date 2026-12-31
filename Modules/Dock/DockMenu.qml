import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import Quickshell.Widgets
import "../../Helpers/DockModel.js" as DockModel
import qs.Commons
import qs.Modules.Panels.Settings
import qs.Services.UI
import qs.Widgets

PopupWindow {
  id: root

  property var toplevel: null
  property var appData: null
  property Item anchorItem: null
  property ShellScreen targetScreen: null
  // Open windows, the last used one first.
  property var recentWindows: []

  property string menuMode: "app" // "app", "separator", "launcher" or "dock"
  property string launcherWidgetSection: ""
  property int launcherWidgetIndex: -1
  property var launcherWidgetSettings: ({})

  property bool hovered: menuHoverHandler.hovered
  property var onAppClosed: null // Callback function for when an app is closed
  property bool canAutoClose: false
  property int presentationGeneration: 0
  NPresentationAnchor {
    id: requestAnchor
    onInvalidated: root.hide()
  }
  function cancelPendingPresentation() {
    presentationGeneration++;
    pinCloseTimer.stop();
    closeTimer.stop();
    gracePeriodTimer.stop();
  }
  onVisibleChanged: {
    if (!visible)
      cancelPendingPresentation();
  }

  // Track which menu item is hovered
  property int hoveredItem: -1 // -1: none, otherwise the index of the item in `items`

  property var items: []

  signal requestClose

  property real menuContentWidth: 160
  property real menuMinWidth: 120
  property real menuMaxWidth: 360
  property real menuMaxHeight: Math.max(180, Math.min(420, Math.round((targetScreen ? targetScreen.height : 600) * 0.3)))
  property int separatorCompactHeight: Style.borderS + Style.margin2S
  property string forcedGroupMenuMode: ""
  readonly property int separatorIndex: {
    for (let i = 0; i < root.items.length; i++) {
      if (root.items[i] && root.items[i].separator === true)
        return i;
    }
    return -1;
  }
  readonly property bool splitExtendedLayout: separatorIndex >= 0
  readonly property var scrollItems: splitExtendedLayout ? root.items.slice(0, separatorIndex) : root.items
  readonly property var fixedItems: splitExtendedLayout ? root.items.slice(separatorIndex + 1) : []
  readonly property real menuInnerHeight: Math.max(0, implicitHeight - Style.margin2M)
  readonly property real fixedActionsHeight: listHeight(fixedItems)
  readonly property real separatorBlockHeight: splitExtendedLayout ? separatorCompactHeight : 0
  readonly property real scrollAreaHeight: splitExtendedLayout ? Math.max(0, menuInnerHeight - fixedActionsHeight - separatorBlockHeight) : menuInnerHeight
  readonly property bool listOverflowing: menuFlick && menuFlick.contentHeight > menuFlick.height
  readonly property real menuBodyHeight: {
    if (splitExtendedLayout) {
      return listHeight(scrollItems) + separatorBlockHeight + fixedActionsHeight;
    }
    return listHeight(root.items);
  }

  // Its border is outside the frame's content
  implicitWidth: menuContentWidth + Style.margin2M + 2 * Style.borderS
  implicitHeight: Math.min(menuBodyHeight + Style.margin2M, menuMaxHeight)
  color: "transparent"
  visible: false

  // Hidden elements for measuring an item
  NText {
    id: textMeasure
    visible: false
    pointSize: Style.fontSizeS
    wrapMode: Text.NoWrap
    elide: Text.ElideNone
  }
  AtmoIcon {
    id: iconMeasure
    visible: false
    icon: "adjustments"
    pointSize: Style.fontSizeL
  }

  // Calculate the maximum width needed for all menu items
  function calculateMenuWidth() {
    let maxWidth = 0; // Start with 0, we'll apply minimum later
    if (root.items && root.items.length > 0) {
      for (let i = 0; i < root.items.length; i++) {
        const item = root.items[i];
        if (item && item.text) {
          // Calculate width: margins + icon (if present) + spacing + text width
          let itemWidth = Style.margin2S; // left and right margins

          if (item.icon && item.icon !== "") {
            itemWidth += iconMeasure.implicitWidth + Style.marginS; // icon + spacing
          }

          // Measure actual text width
          textMeasure.text = item.text;
          const textWidth = textMeasure.contentWidth;
          itemWidth += textWidth;

          if (itemWidth > maxWidth) {
            maxWidth = itemWidth;
          }
        }
      }
    }
    // Keep menu readable without allowing extremely wide labels.
    menuContentWidth = Math.max(menuMinWidth, Math.min(menuMaxWidth, Math.ceil(maxWidth)));
  }

  function getCurrentAppId() {
    return appData?.appId || toplevel?.appId || "";
  }

  function getValidToplevels() {
    if (!ToplevelManager || !ToplevelManager.toplevels)
      return [];
    const source = appData?.toplevels && appData.toplevels.length > 0 ? appData.toplevels : (toplevel ? [toplevel] : []);
    const allToplevels = ToplevelManager.toplevels.values || [];
    return source.filter(window => window && allToplevels.includes(window));
  }

  // The window Focus and Close are about, the same one a click on the icon finds.
  function getPrimaryToplevel() {
    return DockModel.recentWindow(getValidToplevels(), recentWindows);
  }

  function isItemActionable(index) {
    if (index < 0 || index >= root.items.length)
      return false;
    const item = root.items[index];
    return item && typeof item.action === "function";
  }

  function rowHeightForItem(item) {
    return item && item.separator === true ? 16 : 32;
  }

  function listHeight(items) {
    let total = 0;
    if (!items)
      return total;
    for (let i = 0; i < items.length; i++) {
      total += rowHeightForItem(items[i]);
    }
    return total;
  }

  function initItems() {
    root.items = menuItems().map(presentItem);
    // Force width recalculation when items change
    calculateMenuWidth();
  }

  function menuItems() {
    const dock = Settings.data.dock;
    switch (menuMode) {
    case "launcher":
      return [
            {
              "does": "dock-settings"
            },
            {
              "does": "launcher-settings"
            }
          ];
    case "dock":
      return DockModel.dockMenu(dock);
    case "separator":
      return DockModel.separatorMenu(dock);
    default:
      const appId = getCurrentAppId();
      return DockModel.appMenu(getValidToplevels(), {
                                 "kept": DockItemsService.isAppKept(appId),
                                 "grouped": dock.groupApps,
                                 "style": forcedGroupMenuMode || dock.groupContextMenuMode,
                                 "shortcuts": appShortcuts(appId)
                               });
    }
  }

  // The app-specific actions from its .desktop file
  function appShortcuts(appId) {
    if (!appId || typeof DesktopEntries === 'undefined')
      return [];
    return Array.from(DesktopEntries.heuristicLookup(appId)?.actions ?? []);
  }

  // How an item is drawn and what a click on it runs.
  function presentItem(item) {
    const appId = getCurrentAppId();
    switch (item.does) {
    case "separator":
      return {
        "separator": true
      };
    case "show":
      return {
        "icon": item.window === ToplevelManager?.activeToplevel ? "circle-filled" : "square-rounded",
        "text": item.window.title?.trim() ? item.window.title : appId,
        "action": () => handleFocus(item.window)
      };
    case "focus":
      return {
        "text": I18n.tr("common.focus"),
        "action": () => handleFocus(getPrimaryToplevel())
      };
    case "keep":
      return {
        "icon": "pin",
        "text": I18n.tr("actions.keep-in-dock"),
        "action": () => handleKeep(appId)
      };
    case "remove":
      return {
        "icon": "unpin",
        "text": I18n.tr("actions.remove-from-dock"),
        "action": () => handleRemove(appId)
      };
    case "add-separator":
      return {
        "icon": "separator-vertical",
        "text": I18n.tr("actions.add-separator"),
        "action": () => handleAddSeparator(appId)
      };
    case "remove-separator":
      return {
        "icon": "unpin",
        "text": I18n.tr("actions.remove-separator"),
        "action": () => handleRemove(appId)
      };
    case "close":
      return {
        "text": I18n.tr("common.close"),
        "action": () => handleClose(getPrimaryToplevel())
      };
    case "close-all":
      return {
        "text": I18n.tr("actions.close-all"),
        "action": () => handleCloseAll(getValidToplevels())
      };
    case "shortcut":
      return {
        "text": item.shortcut.name,
        "action": () => handleShortcut(item.shortcut)
      };
    case "hiding-on":
      return {
        "icon": "eye-off",
        "text": I18n.tr("actions.turn-hiding-on"),
        "action": () => handleHiding(true)
      };
    case "hiding-off":
      return {
        "icon": "eye",
        "text": I18n.tr("actions.turn-hiding-off"),
        "action": () => handleHiding(false)
      };
    case "magnification-on":
      return {
        "icon": "zoom-in",
        "text": I18n.tr("actions.turn-magnification-on"),
        "action": () => handleMagnification(true)
      };
    case "magnification-off":
      return {
        "icon": "zoom-out",
        "text": I18n.tr("actions.turn-magnification-off"),
        "action": () => handleMagnification(false)
      };
    case "dock-settings":
      return {
        "icon": "adjustments",
        "text": I18n.tr("actions.dock-settings"),
        "action": () => handleDockSettings()
      };
    case "launcher-settings":
      return {
        "icon": "adjustments",
        "text": I18n.tr("actions.launcher-settings"),
        "action": () => handleLauncherSettings()
      };
    }
  }

  // Dock position for context menu placement
  property string dockPosition: "bottom"

  anchor.item: anchorItem
  // Position menu on opposite side of dock with comfortable spacing
  anchor.rect.x: {
    if (!anchorItem)
      return 0;
    switch (dockPosition) {
    case "left":
      return anchorItem.width + Style.marginL; // Open to right of dock
    case "right":
      return -implicitWidth - Style.marginL; // Open to left of dock
    default:
      return (anchorItem.width - implicitWidth) / 2; // Center horizontally
    }
  }
  anchor.rect.y: {
    if (!anchorItem)
      return 0;
    switch (dockPosition) {
    case "top":
      return anchorItem.height + Style.marginL; // Open below dock
    case "bottom":
      return -implicitHeight - Style.marginL; // Open above dock (default)
    case "left":
    case "right":
      return (anchorItem.height - implicitHeight) / 2; // Center vertically
    default:
      return -implicitHeight - Style.marginL;
    }
  }

  function show(item, toplevelData, screen, groupModeOverride) {
    if (!item) {
      return;
    }

    cancelPendingPresentation();
    // First hide completely
    visible = false;
    requestAnchor.request(item, toplevelData && toplevelData.appId !== undefined ? toplevelData.appId : undefined);
    if (!requestAnchor.valid)
      return;

    // Then set up new data
    anchorItem = item;
    if (toplevelData && typeof toplevelData === "object" && (toplevelData.appId !== undefined || toplevelData.toplevels !== undefined)) {
      appData = toplevelData;
      toplevel = toplevelData.toplevel || null;
    } else {
      appData = toplevelData ? {
                                 "appId": toplevelData.appId,
                                 "toplevel": toplevelData,
                                 "toplevels": toplevelData ? [toplevelData] : []
                               } : null;
      toplevel = toplevelData;
    }
    targetScreen = screen || null;
    forcedGroupMenuMode = groupModeOverride || "";
    initItems();

    visible = true;
    canAutoClose = false;
    gracePeriodTimer.restart();
  }

  // Helper function to determine which menu item is under the mouse
  function getHoveredItem(mouseY) {
    const startY = Style.marginM;
    const localY = mouseY - startY;

    if (localY < 0)
      return -1;

    function findIndexInList(items, relativeY, baseIndex) {
      let offset = 0;
      for (let i = 0; i < items.length; i++) {
        const h = rowHeightForItem(items[i]);
        if (relativeY >= offset && relativeY < offset + h)
          return baseIndex + i;
        offset += h;
      }
      return -1;
    }

    if (splitExtendedLayout) {
      if (localY < scrollAreaHeight) {
        return findIndexInList(scrollItems, localY + (menuFlick ? menuFlick.contentY : 0), 0);
      }
      if (localY < scrollAreaHeight + separatorBlockHeight) {
        return -1;
      }
      return findIndexInList(fixedItems, localY - scrollAreaHeight - separatorBlockHeight, separatorIndex + 1);
    } else {
      return findIndexInList(scrollItems, localY + (menuFlick ? menuFlick.contentY : 0), 0);
    }
  }

  function fixedItemGlobalIndex(localIndex) {
    if (!splitExtendedLayout)
      return localIndex;
    return separatorIndex + 1 + localIndex;
  }

  function isScrollableHovered(mouseY) {
    const localY = mouseY - Style.marginM;
    return localY >= 0 && localY < scrollAreaHeight;
  }

  function onWheelScroll(deltaY) {
    if (!menuFlick || menuFlick.contentHeight <= menuFlick.height)
      return;
    const nextY = menuFlick.contentY - deltaY;
    menuFlick.contentY = Math.max(0, Math.min(nextY, menuFlick.contentHeight - menuFlick.height));
  }

  function resetMenuState() {
    root.items.length = 0;
    root.appData = null;
    root.toplevel = null;
    root.forcedGroupMenuMode = "";
    menuContentWidth = menuMinWidth;
    hoveredItem = -1;
    if (menuFlick)
      menuFlick.contentY = 0;
  }

  function hide() {
    requestAnchor.cancel();
    cancelPendingPresentation();
    visible = false;
    resetMenuState();
  }

  function hideWithoutReset() {
    requestAnchor.cancel();
    cancelPendingPresentation();
    visible = false;
  }

  function closeAndReset() {
    hide();
    root.requestClose();
  }

  function handleFocus(targetToplevel) {
    if (targetToplevel?.activate) {
      targetToplevel.activate();
    }
    closeAndReset();
  }

  function handleKeep(appId) {
    DockItemsService.keepApp(appId);
    pinCloseTimer.restart();
  }

  function handleAddSeparator(appId) {
    DockItemsService.addSeparatorAfter(appId);
    pinCloseTimer.restart();
  }

  // An app or a separator
  function handleRemove(name) {
    DockItemsService.remove(name);
    pinCloseTimer.restart();
  }

  Timer {
    id: pinCloseTimer
    interval: 0
    property int generation: -1
    onRunningChanged: {
      if (running)
        generation = root.presentationGeneration;
    }
    onTriggered: {
      if (generation === root.presentationGeneration && root.visible)
        root.closeAndReset();
    }
  }

  function handleClose(targetToplevel) {
    const isValidToplevel = targetToplevel && ToplevelManager && ToplevelManager.toplevels.values.includes(targetToplevel);

    if (isValidToplevel && targetToplevel.close) {
      targetToplevel.close();
      if (root.onAppClosed && typeof root.onAppClosed === "function") {
        Qt.callLater(root.onAppClosed);
      }
    }
    closeAndReset();
  }

  function handleCloseAll(windows) {
    windows.forEach(window => {
      if (window && ToplevelManager && ToplevelManager.toplevels.values.includes(window) && window.close) {
        window.close();
      }
    });
    if (root.onAppClosed && typeof root.onAppClosed === "function") {
      Qt.callLater(root.onAppClosed);
    }
    closeAndReset();
  }

  function handleShortcut(shortcut) {
    if (shortcut.command && shortcut.command.length > 0) {
      Quickshell.execDetached(shortcut.command);
    } else if (shortcut.execute) {
      shortcut.execute();
    }
    if (Settings.data.dock.dockType === "attached") {
      const panel = PanelService.getPanel("staticDockPanel", root.screen, false);
      if (panel)
        panel.close();
    }
    closeAndReset();
  }

  function handleHiding(on) {
    Settings.data.dock.displayMode = on ? "auto_hide" : "always_visible";
    closeAndReset();
  }

  function handleMagnification(on) {
    Settings.data.dock.magnification = on;
    closeAndReset();
  }

  function handleLauncherSettings() {
    if (targetScreen) {
      var panel = PanelService.getPanel("settingsPanel", targetScreen);
      panel.requestedTab = SettingsPanel.Tab.Launcher;
      panel.toggle();
    }
    closeAndReset();
  }

  function handleDockSettings() {
    if (targetScreen) {
      var panel = PanelService.getPanel("settingsPanel", targetScreen);
      panel.requestedTab = SettingsPanel.Tab.Dock;
      panel.toggle();
    }
    closeAndReset();
  }

  function handleLauncherWidgetSettings() {
    if (targetScreen && launcherWidgetSection && launcherWidgetIndex >= 0) {
      BarService.openWidgetSettings(targetScreen, launcherWidgetSection, launcherWidgetIndex, "Launcher", launcherWidgetSettings || {});
    }
    closeAndReset();
  }

  // Short delay to ignore spurious events
  Timer {
    id: gracePeriodTimer
    interval: 1500
    repeat: false
    property int generation: -1
    onRunningChanged: {
      if (running)
        generation = root.presentationGeneration;
    }
    onTriggered: {
      if (generation !== root.presentationGeneration || !root.visible)
        return;
      root.canAutoClose = true;
      if (!menuHoverHandler.hovered) {
        closeTimer.start();
      }
    }
  }

  Timer {
    id: closeTimer
    interval: 500
    repeat: false
    running: false
    property int generation: -1
    onRunningChanged: {
      if (running)
        generation = root.presentationGeneration;
    }
    onTriggered: {
      if (generation === root.presentationGeneration && root.visible && root.canAutoClose && !menuHoverHandler.hovered)
        root.hideWithoutReset();
    }
  }

  Rectangle {
    anchors.fill: parent
    anchors.margins: border.width
    color: AtmoColor.mSurfaceVariant
    radius: Style.radiusS
    border.color: AtmoColor.mOutline
    border.width: Style.borderS

    HoverHandler {
      id: menuHoverHandler
      acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
      onHoveredChanged: {
        if (hovered) {
          closeTimer.stop();
        } else {
          root.hoveredItem = -1;
          if (root.canAutoClose) {
            closeTimer.start();
          }
        }
      }
    }

    WheelHandler {
      acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
      onWheel: event => {
        if (!root.isScrollableHovered(event.y))
          return;
        const delta = event.pixelDelta.y !== 0 ? event.pixelDelta.y : event.angleDelta.y / 2;
        root.onWheelScroll(delta);
        event.accepted = true;
      }
    }

    Flickable {
      id: menuFlick
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.top: parent.top
      anchors.leftMargin: Style.marginM
      anchors.rightMargin: Style.marginM
      anchors.topMargin: Style.marginM
      height: root.scrollAreaHeight
      clip: true
      contentWidth: width
      contentHeight: scrollColumn.height
      flickableDirection: Flickable.VerticalFlick
      boundsBehavior: Flickable.StopAtBounds
      interactive: contentHeight > height

      ScrollBar.vertical: ScrollBar {
        id: menuScrollBar
        policy: ScrollBar.AsNeeded
        visible: root.listOverflowing
        interactive: true
        hoverEnabled: true
      }

      Column {
        id: scrollColumn
        width: menuFlick.width
        spacing: 0

        Repeater {
          model: root.scrollItems

          Rectangle {
            readonly property bool isSeparator: modelData && modelData.separator === true
            width: scrollColumn.width
            height: root.rowHeightForItem(modelData)
            color: (!isSeparator && root.hoveredItem === index) ? AtmoColor.mHover : "transparent"
            radius: Style.radiusXS

            Row {
              id: rowLayout
              anchors.left: parent.left
              anchors.right: parent.right
              anchors.verticalCenter: parent.verticalCenter
              anchors.leftMargin: Style.marginS
              anchors.rightMargin: Style.marginS
              spacing: Style.marginS
              visible: !isSeparator

              AtmoIcon {
                visible: modelData.icon !== undefined
                icon: modelData.icon || ""
                pointSize: Style.fontSizeL
                color: root.hoveredItem === index ? AtmoColor.mOnHover : AtmoColor.mOnSurfaceVariant
                anchors.verticalCenter: parent.verticalCenter
              }

              NText {
                text: modelData.text || ""
                pointSize: Style.fontSizeS
                color: root.hoveredItem === index ? AtmoColor.mOnHover : AtmoColor.mOnSurfaceVariant
                anchors.verticalCenter: parent.verticalCenter
                width: rowLayout.width - x
                elide: Text.ElideRight
              }
            }

            MouseArea {
              anchors.fill: parent
              enabled: !parent.isSeparator && root.isItemActionable(index)
              hoverEnabled: true
              cursorShape: Qt.PointingHandCursor
              acceptedButtons: Qt.LeftButton

              onEntered: {
                root.hoveredItem = index;
              }

              onExited: {
                if (root.hoveredItem === index) {
                  root.hoveredItem = -1;
                }
              }

              onClicked: {
                if (root.isItemActionable(index)) {
                  root.items[index].action.call();
                }
              }
            }
          }
        }
      }
    }

    Rectangle {
      id: separator
      visible: root.splitExtendedLayout
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.top: menuFlick.bottom
      anchors.leftMargin: Style.marginS
      anchors.rightMargin: Style.marginS
      anchors.topMargin: Style.marginS
      height: Style.borderS
      color: Qt.alpha(AtmoColor.mOutline, 0.7)
      radius: Style.radiusXS
    }

    Column {
      id: fixedColumn
      visible: root.splitExtendedLayout && root.fixedItems.length > 0
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.bottom: parent.bottom
      anchors.leftMargin: Style.marginM
      anchors.rightMargin: Style.marginM
      anchors.topMargin: Style.marginS
      anchors.bottomMargin: Style.marginM
      anchors.top: separator.bottom
      spacing: 0

      Repeater {
        model: root.fixedItems

        Rectangle {
          id: fixedItemRect
          readonly property int globalIndex: root.fixedItemGlobalIndex(index)
          width: fixedColumn.width
          height: root.rowHeightForItem(modelData)
          color: root.hoveredItem === globalIndex ? AtmoColor.mHover : "transparent"
          radius: Style.radiusXS

          Row {
            id: fixedRowLayout
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.leftMargin: Style.marginS
            anchors.rightMargin: Style.marginS
            spacing: Style.marginS

            AtmoIcon {
              icon: modelData.icon
              pointSize: Style.fontSizeL
              color: root.hoveredItem === fixedItemRect.globalIndex ? AtmoColor.mOnHover : AtmoColor.mOnSurfaceVariant
              visible: icon !== ""
              anchors.verticalCenter: parent.verticalCenter
            }

            NText {
              text: modelData.text
              pointSize: Style.fontSizeS
              color: root.hoveredItem === fixedItemRect.globalIndex ? AtmoColor.mOnHover : AtmoColor.mOnSurfaceVariant
              anchors.verticalCenter: parent.verticalCenter
              width: fixedRowLayout.width - x
              elide: Text.ElideRight
            }
          }

          MouseArea {
            anchors.fill: parent
            enabled: root.isItemActionable(parent.globalIndex)
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            acceptedButtons: Qt.LeftButton

            onEntered: {
              root.hoveredItem = parent.globalIndex;
            }

            onExited: {
              if (root.hoveredItem === parent.globalIndex) {
                root.hoveredItem = -1;
              }
            }

            onClicked: {
              if (root.isItemActionable(parent.globalIndex)) {
                root.items[parent.globalIndex].action.call();
              }
            }
          }
        }
      }
    }
  }
}
