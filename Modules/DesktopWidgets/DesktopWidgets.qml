pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Effects
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import "../../Helpers/DesktopWidgetGeometry.js" as Geometry
import "../../Helpers/RecordListEditor.js" as Lists
import "../../Helpers/ViewportGeometry.js" as Viewport
import qs.Commons
import qs.Modules.Panels.Settings
import qs.Services.Compositor
import qs.Services.Control
import qs.Services.Plugins
import qs.Services.Power
import qs.Services.UI
import qs.Widgets

Variants {
  id: root
  model: Quickshell.screens

  // Direct binding to registry's widgets property for reactivity
  readonly property var registeredWidgets: DesktopWidgetRegistry.widgets

  // Force reload counter - incremented when plugin widget registry changes
  property int pluginReloadCounter: 0

  Component.onCompleted: DesktopWidgetRegistry.pluginWidgetRegistryUpdated.connect(function () {
    root.pluginReloadCounter++;
    Logger.d("DesktopWidgets", "Plugin widget registry updated, reload counter:", root.pluginReloadCounter);
  })

  delegate: Loader {
    id: screenLoader
    required property ShellScreen modelData

    readonly property string layoutOwner: DesktopWidgetRegistry.ownerForScreen(modelData?.name || "")
    readonly property var screenWidgets: DesktopWidgetRegistry.getWidgetsForMonitor(layoutOwner)

    // Only create PanelWindow if enabled AND (screen has widgets OR in edit mode)
    // During compositor overview, show widgets only when overviewEnabled is true.
    active: modelData && Settings.data.desktopWidgets.enabled && (screenWidgets.length > 0 || DesktopWidgetRegistry.editMode) && (!CompositorService.overviewActive || Settings.data.desktopWidgets.overviewEnabled) && (!PowerProfileService.atmospheraPerformanceMode || !Settings.data.atmospheraPerformance.disableDesktopWidgets) && !PanelService.lockScreen
            ?.active

    sourceComponent: PanelWindow {
      id: window
      color: "transparent"
      screen: screenLoader.modelData
      mask: null

      WlrLayershell.layer: WlrLayer.Bottom
      WlrLayershell.exclusionMode: ExclusionMode.Ignore
      WlrLayershell.namespace: "atmosphera-desktop-widgets-" + (screen?.name || "unknown")

      readonly property size viewport: Qt.size(widgetsContainer.width, widgetsContainer.height)
      readonly property bool viewportReady: viewport.width > 0 && viewport.height > 0 && viewport.width === screen?.width && viewport.height === screen?.height
      property int mountRevision: 0
      readonly property var measurements: measureMountedWidgets(mountRevision)
      readonly property bool legacyDisplayValid: viewportReady && Geometry.legacyDisplayValid(screenLoader.layoutOwner, screen?.name, measurements, viewport)

      function measureMountedWidgets(revision) {
        return screenLoader.screenWidgets.map((row, index) => {
          const loader = widgetRepeater.itemAt(index) as PluginWidgetLoader;
          // The repeater and the settings view expose separate QML copies.
          if (!loader || !loader.item || Lists.stamp(loader.modelData) !== Lists.stamp(row))
            return null;
          const wrapper = loader.item as DraggableDesktopWidget;
          if (!wrapper)
            return false; // A loaded bare plugin does not use this placement contract.
          return {
            row: row,
            savedRect: wrapper.savedRect,
            placement: wrapper.savedPlacement
          };
        });
      }

      function migrateMountedWidgets() {
        if (legacyDisplayValid)
          DesktopWidgetRegistry.migrateMountedPlacement(screenLoader.layoutOwner, screen?.name, measurements, viewport);
      }

      onLegacyDisplayValidChanged: Qt.callLater(migrateMountedWidgets)
      onMeasurementsChanged: Qt.callLater(migrateMountedWidgets)
      onViewportChanged: Qt.callLater(migrateMountedWidgets)

      Connections {
        target: DesktopWidgetRegistry
        function onPlacementMigrationBlockedChanged() {
          if (!DesktopWidgetRegistry.placementMigrationBlocked)
            Qt.callLater(window.migrateMountedWidgets);
        }
      }

      anchors {
        top: true
        bottom: true
        right: true
        left: true
      }

      Component.onCompleted: {
        Logger.d("DesktopWidgets", "Created panel window for", screen?.name);
      }

      // Add a new widget to the current screen
      function addWidgetToCurrentScreen(widgetId, x, y, onAdded) {
        const owner = screenLoader.layoutOwner;
        const screen = window.screen;
        if (!screen || !owner)
          return false;
        var newWidget = {
          "id": widgetId
        };

        // Load default metadata if available
        var metadata = DesktopWidgetRegistry.widgetMetadata[widgetId];
        if (metadata) {
          Object.keys(metadata).forEach(function (key) {
            newWidget[key] = metadata[key];
          });
        }

        // When added from context menu, make the widget visible immediately
        newWidget.showBackground = true;
        newWidget.roundedCorners = true;

        // Shortcuts have a known tile; other widget types use this placement
        // estimate until their own content determines their footprint.
        const grid = Settings.data.desktopWidgets.gridSnap;
        const tile = Geometry.shortcutSize(1, newWidget.showLabel ?? true, grid);
        const pos = Geometry.centeredPosition(x ?? viewport.width / 2, y ?? viewport.height / 2, viewport.width, viewport.height, tile, grid);
        newWidget.x = pos.x;
        newWidget.y = pos.y;
        newWidget.scale = 1.0;
        if (widgetId === "AppShortcut" && viewportReady)
          newWidget.screenPlacement = Geometry.anchorFromRect(Qt.rect(pos.x, pos.y, tile.width, tile.height), viewport);

        return DesktopWidgetRegistry.addWidget(owner, newWidget, function (result, index) {
          if (result.status === "admitted" && result.refreshState === "current" && typeof onAdded === "function")
            onAdded(newWidget, index, screen, tile, DesktopWidgetRegistry.createWidgetSettingsEditor(owner, index));
        });
      }

      function buildDesktopContextMenuModel() {
        var items = Settings.data.desktopContextMenu?.items || [];
        var model = [];
        for (var i = 0; i < items.length; i++) {
          var item = items[i];
          if (item.id === "divider")
            continue;
          model.push({
                       action: item.id,
                       text: I18n.tr("panels.desktop-widgets.menu-" + item.id)
                     });
        }
        return model;
      }

      function iconForAction(action) {
        switch (action) {
        case "add-app-shortcut":
          return Icon.add;
        case "change-wallpaper":
          return Icon.settingsWallpaper;
        case "display-settings":
          return Icon.settingsDisplay;
        case "toggle-edit-mode":
          return Icon.edit;
        default:
          return Icon.add;
        }
      }

      function handleDesktopContextMenuAction(action, x, y) {
        Logger.d("DesktopWidgets", "handleDesktopContextMenuAction:", action, x, y);
        switch (action) {
        case "add-app-shortcut":
          addWidgetToCurrentScreen("AppShortcut", x, y, function (widgetData, index, screen, tile, capturedEditor) {
            if (!capturedEditor)
              return;
            DesktopWidgetRegistry.openWidgetSettings(screen, index, "AppShortcut", widgetData, function (scrn, wi, wid, editor) {
              editor.removeIfUnassigned();
            }, widgetData.x, widgetData.y, tile.width, tile.height, capturedEditor);
          });
          return true;
        case "change-wallpaper":
          SettingsPanelService.openToTab(SettingsPanel.Tab.Wallpaper, -1, window.screen);
          return false;
        case "display-settings":
          SettingsPanelService.openToTab(SettingsPanel.Tab.Display, -1, window.screen);
          return false;
        case "toggle-edit-mode":
          DesktopWidgetRegistry.editMode = !DesktopWidgetRegistry.editMode;
          return false;
        }
        return false;
      }

      // Temporary storage for context menu click coordinates
      property real _desktopClickX: 0
      property real _desktopClickY: 0

      function _onDesktopContextMenuAction(action) {
        Logger.d("DesktopWidgets", "Desktop context menu action:", action, "at", _desktopClickX, _desktopClickY);
        var keepOpen = handleDesktopContextMenuAction(action, _desktopClickX, _desktopClickY);
        return keepOpen;
      }

      function showDesktopContextMenu(globalX, globalY) {
        if (!Settings.data.desktopContextMenu?.enabled)
          return;
        var menuItems = Settings.data.desktopContextMenu?.items || [];
        if (menuItems.length === 0)
          return;
        var popupMenuWindow = PanelService.getPopupMenuWindow(window.screen);
        if (!popupMenuWindow)
          return;

        _desktopClickX = globalX;
        _desktopClickY = globalY;

        popupMenuWindow.showDynamicContextMenu(buildDesktopContextMenuModel(), globalX, globalY, _onDesktopContextMenuAction);
      }

      Item {
        id: widgetsContainer
        anchors.fill: parent

        // Visual grid overlay - shown when grid snap is enabled in edit mode
        // Using Loader to properly unload Canvas when not needed
        Loader {
          id: gridOverlayLoader
          active: DesktopWidgetRegistry.editMode && Settings.data.desktopWidgets.enabled && Settings.data.desktopWidgets.gridSnap
          anchors.fill: parent
          z: -1  // Behind widgets but above background
          asynchronous: false

          sourceComponent: Canvas {
            id: gridOverlay
            anchors.fill: parent
            opacity: 0.3

            // Grid size calculated based on screen resolution - matches DraggableDesktopWidget
            // Ensures grid lines pass through the screen center on both axes
            onPaint: {
              const ctx = getContext("2d");
              ctx.reset();
              ctx.strokeStyle = AtmoColor.mPrimary;
              ctx.lineWidth = 1;

              // Draw vertical lines
              for (let x = 0; x <= width; x += Geometry.cellWidth) {
                ctx.beginPath();
                ctx.moveTo(x, 0);
                ctx.lineTo(x, height);
                ctx.stroke();
              }

              // Draw horizontal lines
              for (let y = 0; y <= height; y += Geometry.cellHeight) {
                ctx.beginPath();
                ctx.moveTo(0, y);
                ctx.lineTo(width, y);
                ctx.stroke();
              }
            }

            // Repaint when size changes
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()

            Component.onCompleted: {
              requestPaint();
            }

            Connections {
              target: Settings.data.desktopWidgets
              function onGridSnapChanged() {
                if (gridOverlayLoader.active) {
                  gridOverlay.requestPaint();
                }
              }
            }

            Connections {
              target: DesktopWidgetRegistry
              function onEditModeChanged() {
                if (gridOverlayLoader.active) {
                  gridOverlay.requestPaint();
                }
              }
            }
          }
        }

        // Load widgets dynamically from per-monitor array
        Repeater {
          id: widgetRepeater
          model: screenLoader.screenWidgets
          onItemAdded: window.mountRevision++
          onItemRemoved: window.mountRevision++

          delegate: PluginWidgetLoader {
            id: widgetLoader
            // Bind to registeredWidgets and pluginReloadCounter to re-evaluate when plugins register/unregister
            active: (modelData.id in root.registeredWidgets) && (root.pluginReloadCounter >= 0)

            required property var modelData
            required property int index
            readonly property bool _isPlugin: DesktopWidgetRegistry.isPluginWidget(modelData.id)
            entryPoint: "desktopWidget"
            pluginKey: _isPlugin ? modelData.id.substring(7) : ""
            pluginSelection: _isPlugin ? DesktopWidgetRegistry.getPluginSelection(modelData.id) : null
            pluginApi: _placedApi
            pluginContext: _currentContext
            surfaceHostId: "desktop-widgets:" + (window.screen?.name ?? "")
            surfaceHostKind: "desktop"
            surfacePlacement: ({
                                 output: window.screen?.name ?? "",
                                 layoutOwner: screenLoader.layoutOwner,
                                 index: widgetLoader.index
                               })

            // Widgets use setSource() so that their context values are set as
            // initial properties, available during Component.onCompleted. This
            // prevents registration-key mismatches in widgets that build IDs
            // from screen.name.
            Component.onCompleted: _loadCoreWidget()

            onActiveChanged: {
              if (active)
                _loadCoreWidget();
            }

            // Context for a plugin widget (shared-loader design 3.1, desktopWidget)
            function _pluginContext() {
              return {
                "screen": window.screen,
                "widgetData": modelData,
                "widgetIndex": index
              };
            }

            readonly property var _currentContext: _pluginContext()
            // A move can replace the placement API and therefore the loaded widget.
            function _instancePlacement() {
              return {
                "kind": "desktop",
                "screenName": screenLoader.layoutOwner,
                "index": index
              };
            }

            readonly property var _placedApi: _isPlugin ? PluginInstances.apiFor(modelData.id.substring(7), _instancePlacement()) : null

            PluginInvocationPlacement {
              api: _isPlugin ? item?.pluginApi ?? null : null
            }

            function _loadCoreWidget() {
              if (_isPlugin || !root.registeredWidgets[modelData.id])
                return;

              // Core widgets use explicit URLs: inline Component.url points
              // to the registry file rather than the widget file.
              var url = DesktopWidgetRegistry.widgetUrls[modelData.id];
              if (url)
                setSource(url, {
                            "theme": DesktopWidgetRegistry.coreTheme,
                            "screen": window.screen,
                            "widgetData": modelData,
                            "widgetIndex": index
                          });
            }

            onLoaded: {
              if (item) {
                const wrapper = item as DraggableDesktopWidget;
                if (_isPlugin) {
                  syncPluginContext();
                  if (wrapper)
                    wrapper._menuApi = item.pluginApi;
                }
                item.parent = widgetsContainer;
                if (wrapper) {
                  wrapper.desktopViewport = Qt.binding(() => window.viewport);
                  wrapper.preserveLegacyPlacement = Qt.binding(() => window.legacyDisplayValid);
                }
              }
            }
          }
        }

        // Desktop click handler — catches clicks on empty desktop space
        // Widget MouseAreas at higher z-order intercept events on their areas first
        MouseArea {
          id: desktopClickArea
          anchors.fill: parent
          z: -2
          acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
          onClicked: mouse => {
            var screenName = window.screen?.name || "";
            var globalPos = mapToItem(null, mouse.x, mouse.y);
            if (mouse.button === Qt.LeftButton) {
              HooksService.runHandler("desktopLeftClick", () => {
                HooksService.executeDesktopLeftClickHook(screenName, globalPos.x, globalPos.y);
              });
            } else if (mouse.button === Qt.RightButton) {
              HooksService.runHandler("desktopRightClick", () => {
                HooksService.executeDesktopRightClickHook(screenName, globalPos.x, globalPos.y);
                showDesktopContextMenu(globalPos.x, globalPos.y);
              });
            } else if (mouse.button === Qt.MiddleButton) {
              HooksService.runHandler("desktopMiddleClick", () => {
                HooksService.executeDesktopMiddleClickHook(screenName, globalPos.x, globalPos.y);
              });
            }
          }
        }

        // Edit mode controls panel
        Rectangle {
          id: editModeControlsPanel
          visible: DesktopWidgetRegistry.editMode && Settings.data.desktopWidgets.enabled

          readonly property string barPos: Settings.getBarPositionForScreen(window.screen?.name)
          readonly property bool barFloating: Settings.data.bar.barType === "floating"
          readonly property real barHeight: Style.getBarHeightForScreen(window.screen?.name)

          readonly property int barOffsetTop: {
            if (barPos !== "top")
              return Style.marginM;
            const floatMarginV = barFloating ? Math.ceil(Settings.data.bar.marginVertical) : 0;
            return barHeight + floatMarginV + Style.marginM;
          }
          readonly property int barOffsetRight: {
            if (barPos !== "right")
              return Style.marginM;
            const floatMarginH = barFloating ? Math.ceil(Settings.data.bar.marginHorizontal) : 0;
            return barHeight + floatMarginH + Style.marginM;
          }

          // Internal state for drag tracking (session-only, resets on restart)
          QtObject {
            id: panelInternal
            property bool isDragging: false
            property real dragOffsetX: 0
            property real dragOffsetY: 0
            // Default position: top-right corner accounting for bar
            property var remembered: null
          }

          // Reset position when bar position changes
          Connections {
            target: Settings.data.bar
            function onPositionChanged() {
              panelInternal.remembered = null;
            }
          }

          readonly property var fittedRect: fitToolbar()

          function fitToolbar() {
            const preferred = panelInternal.isDragging ? Qt.point(panelInternal.dragOffsetX, panelInternal.dragOffsetY) : panelInternal.remembered ?? Qt.point(window.viewport.width - width - barOffsetRight, barOffsetTop);
            return Viewport.fitViewportRect(Qt.rect(preferred.x, preferred.y, width, height), window.viewport, {
                                              preserveAspect: true
                                            });
          }

          x: fittedRect.x
          y: fittedRect.y
          transformOrigin: Item.TopLeft
          scale: width > 0 ? fittedRect.width / width : 1

          width: controlsLayout.implicitWidth + Style.margin2XL
          height: controlsLayout.implicitHeight + Style.margin2XL

          color: Qt.rgba(AtmoColor.mSurface.r, AtmoColor.mSurface.g, AtmoColor.mSurface.b, 0.85)
          radius: Style.radiusL
          border {
            width: Style.borderS
            color: AtmoColor.mOutline
          }
          z: 9999

          // Drag area for relocating the panel
          MouseArea {
            id: dragArea
            anchors.fill: parent
            cursorShape: panelInternal.isDragging ? Qt.ClosedHandCursor : Qt.OpenHandCursor

            property point pressPos: Qt.point(0, 0)
            property point dragOrigin: Qt.point(0, 0)

            onPressed: mouse => {
              pressPos = mapToItem(widgetsContainer, mouse.x, mouse.y);
              dragOrigin = Qt.point(editModeControlsPanel.x, editModeControlsPanel.y);
              panelInternal.dragOffsetX = editModeControlsPanel.x;
              panelInternal.dragOffsetY = editModeControlsPanel.y;
              panelInternal.isDragging = true;
            }

            onPositionChanged: mouse => {
              if (panelInternal.isDragging && pressed) {
                var currentPos = mapToItem(widgetsContainer, mouse.x, mouse.y);
                var deltaX = currentPos.x - pressPos.x;
                var deltaY = currentPos.y - pressPos.y;

                panelInternal.dragOffsetX = dragOrigin.x + deltaX;
                panelInternal.dragOffsetY = dragOrigin.y + deltaY;
              }
            }

            onReleased: {
              if (panelInternal.isDragging) {
                // A viewport refit changes the preview, not the pointer's displacement.
                if (panelInternal.dragOffsetX !== dragOrigin.x || panelInternal.dragOffsetY !== dragOrigin.y)
                  panelInternal.remembered = Qt.point(editModeControlsPanel.x, editModeControlsPanel.y);
                panelInternal.isDragging = false;
              }
            }

            onCanceled: {
              panelInternal.isDragging = false;
            }
          }

          ColumnLayout {
            id: controlsLayout
            anchors {
              fill: parent
              margins: Style.marginXL
            }
            spacing: Style.marginL

            RowLayout {
              Layout.alignment: Qt.AlignRight
              spacing: Style.marginS

              AtmoIconButton {
                id: addWidgetButton
                icon: Icon.layoutGridAdd
                tooltipText: I18n.tr("tooltips.add-widget")
                onClicked: {
                  var popupMenuWindow = PanelService.getPopupMenuWindow(window.screen);
                  if (popupMenuWindow) {
                    // Build menu items from registry
                    var items = [];
                    var widgets = DesktopWidgetRegistry.widgets;
                    for (var id in widgets) {
                      items.push({
                                   action: id,
                                   text: DesktopWidgetRegistry.getWidgetDisplayName(id),
                                   icon: "layout-grid-add"
                                 });
                    }
                    var globalPos = addWidgetButton.mapToItem(null, 0, addWidgetButton.height + Style.marginS);
                    popupMenuWindow.showDynamicContextMenu(items, globalPos.x, globalPos.y, function (widgetId) {
                      addWidgetToCurrentScreen(widgetId);
                      return false;
                    });
                  }
                }
              }

              AtmoIconButton {
                icon: Icon.grid3x3
                visible: Settings.data.desktopWidgets.gridSnap
                tooltipText: I18n.tr("panels.desktop-widgets.edit-mode-grid-snap-scale-label")
                colorBg: Settings.data.desktopWidgets.gridSnapScale ? AtmoColor.mPrimary : AtmoColor.mSurfaceVariant
                colorFg: Settings.data.desktopWidgets.gridSnapScale ? AtmoColor.mOnPrimary : AtmoColor.mPrimary
                onClicked: Settings.data.desktopWidgets.gridSnapScale = !Settings.data.desktopWidgets.gridSnapScale
              }

              AtmoIconButton {
                icon: Icon.grid4x4
                tooltipText: I18n.tr("panels.desktop-widgets.edit-mode-grid-snap-label")
                colorBg: Settings.data.desktopWidgets.gridSnap ? AtmoColor.mPrimary : AtmoColor.mSurfaceVariant
                colorFg: Settings.data.desktopWidgets.gridSnap ? AtmoColor.mOnPrimary : AtmoColor.mPrimary
                onClicked: Settings.data.desktopWidgets.gridSnap = !Settings.data.desktopWidgets.gridSnap
              }

              AtmoIconButton {
                icon: Icon.settings
                tooltipText: I18n.tr("actions.open-settings")
                onClicked: {
                  SettingsPanelService.toggle(SettingsPanel.Tab.DesktopWidgets, -1, screenLoader.modelData);
                }
              }

              NButton {
                text: I18n.tr("panels.desktop-widgets.edit-mode-exit-button")
                icon: Icon.logout
                outlined: false
                fontSize: Style.fontSizeS
                iconSize: Style.fontSizeM
                onClicked: DesktopWidgetRegistry.editMode = false
              }
            }

            NText {
              Layout.alignment: Qt.AlignRight
              Layout.maximumWidth: 300 * Style.uiScaleRatio
              text: I18n.tr("panels.desktop-widgets.edit-mode-controls-explanation")
              pointSize: Style.fontSizeS
              color: AtmoColor.mOnSurfaceVariant
              horizontalAlignment: Text.AlignRight
              wrapMode: Text.WordWrap
            }
          }
        }
      }
    }
  }
}
