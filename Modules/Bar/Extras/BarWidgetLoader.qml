pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import "../../../Services/Plugins/PluginViewLayout.js" as ViewLayout
import qs.Commons
import qs.Services.Plugins
import qs.Services.Theming
import qs.Services.UI
import qs.Widgets

Item {
  id: root

  required property string widgetId
  required property var widgetScreen
  required property var widgetProps
  property var hostLayout: null
  property PluginThemeSource.Values coreTheme: null

  readonly property PluginViewPresentation _pluginPresentation: PluginViewPresentation {
    view: loader.item as Item
    api: root._isPlugin ? root._placedApi : coreApi
    screen: root.widgetScreen
    placementKey: root.section + ":" + root.sectionIndex + ":" + PluginInstances.barList(screen?.name ?? "") + ":" + root.widgetId
    barEdge: layout.barPosition
    barRect: root.hostLayout?.screenRect ?? Qt.rect(0, 0, 0, 0)
    screenOrigin: root.hostLayout?.screenOrigin ?? Qt.point(0, 0)
    openNativeSettings: root._isPlugin ? null : () => BarService.openWidgetSettings(root.widgetScreen, root.section, root.sectionIndex, root.widgetId, null)
  }

  readonly property QtObject _pluginViewLayout: QtObject {
    id: layout
    readonly property string barPosition: root.hostLayout?.barPosition ?? "none"
    readonly property bool barIsVertical: barPosition === "left" || barPosition === "right"
    readonly property string barDensity: root.hostLayout?.barDensity ?? "default"
    readonly property real barHeight: barPosition === "none" ? 0 : root.hostLayout.barHeight
    readonly property real capsuleHeight: barPosition === "none" ? 0 : root.hostLayout.capsuleHeight
    readonly property real barFontSize: barPosition === "none" ? 0 : root.hostLayout.barFontSize
    readonly property string tooltipDirection: ViewLayout.tooltipDirection(barPosition)
    readonly property bool pillOppositeDirection: barPosition !== "none" && (root.section === "right" || (root.section === "center" && root.sectionIndex < root._currentContext.sectionWidgetsCount / 2))
    readonly property real availableWidth: barPosition === "none" ? 0 : root.hostLayout.availableWidth
    readonly property bool showCapsule: barPosition !== "none" && !!root.hostLayout.showCapsule
    readonly property bool showOutline: barPosition !== "none" && !!root.hostLayout.showOutline
    readonly property int capsuleBorderWidth: barPosition === "none" ? 0 : root.hostLayout.capsuleBorderWidth
  }

  QtObject {
    id: coreApi
    readonly property PluginThemeSource.Values theme: root.coreTheme

    // Native Workspace keeps hover-only tiles alive while their menu owns the popup.
    readonly property bool _contextMenuOpen: PanelService.getPluginPopupMenuWindow(root.widgetScreen)?.ownsPluginMenu(root._pluginPresentation) ?? false

    function layoutFor(item: Item): var {
      return ViewLayout.layoutFor(item);
    }

    function showContextMenu(item: Item, itemsOrBuilder, onTriggered, options): bool {
      return ViewLayout.showContextMenu(coreApi, item, itemsOrBuilder, onTriggered, options);
    }

    function openSettings(item: Item, options = null): bool {
      return ViewLayout.openSettings(coreApi, item, options);
    }
    function showToast(item: Item, request): bool {
      return ViewLayout.showToast(coreApi, item, request);
    }
    function showTooltip(item: Item, content, options = null): bool {
      return ViewLayout.showTooltip(coreApi, item, content, options);
    }
    function updateTooltip(item: Item, content, anchor = null): bool {
      return ViewLayout.updateTooltip(coreApi, item, content, anchor);
    }
    function hideTooltip(item: Item, anchor = null, options = null): bool {
      return ViewLayout.hideTooltip(coreApi, item, anchor, options);
    }
  }

  // Extract section info from widgetProps
  readonly property string section: widgetProps ? (widgetProps.section || "") : ""
  readonly property int sectionIndex: widgetProps ? (widgetProps.sectionWidgetIndex || 0) : 0

  // Store registration key at registration time so unregistration always uses the correct key,
  // even if binding properties (section, sectionIndex) have changed by destruction time
  property string _regScreen: ""
  property string _regSection: ""
  property string _regWidgetId: ""
  property int _regIndex: -1

  function _unregister() {
    if (_regScreen !== "") {
      BarService.unregisterWidget(_regScreen, _regSection, _regWidgetId, _regIndex);
      _regScreen = "";
    }
  }

  // Bar orientation and height for extended click areas
  readonly property string barPosition: hostLayout ? layout.barPosition : Settings.getBarPositionForScreen(widgetScreen?.name)
  readonly property bool isVerticalBar: barPosition === "left" || barPosition === "right"
  readonly property real barHeight: hostLayout ? layout.barHeight : Style.getBarHeightForScreen(widgetScreen?.name)

  // Request full bar dimension from layout to extend click areas above/below widgets
  // For horizontal bars: full bar height, widget's content width
  // For vertical bars: full bar width, widget's content height
  implicitWidth: isVerticalBar ? barHeight : getImplicitSize(loader.item, "implicitWidth")
  implicitHeight: isVerticalBar ? getImplicitSize(loader.item, "implicitHeight") : barHeight

  // Remove layout space left by hidden widgets
  visible: loader.item ? ((loader.item.opacity > 0.0) || (loader.item.hasOwnProperty("hideMode") && loader.item.hideMode === "transparent")) : false

  function getImplicitSize(item, prop) {
    return (item && item.visible) ? Math.round(item[prop]) : 0;
  }

  // A plugin widget whose plugin is still installed but momentarily
  // unloadable keeps its slot: the placeholder renders until the real
  // widget returns (mark-and-remember, no deletion from the layout).
  readonly property var _registeredComponent: BarWidgetRegistry.getWidget(root.widgetId)
  readonly property string _pluginKey: root._isPlugin ? root.widgetId.substring(7) : ""
  readonly property bool _pluginDisabled: root._isPlugin && Registry.isPluginDownloaded(root._pluginKey) && !Registry.isPluginEnabled(root._pluginKey)
  readonly property bool _pluginUnavailable: root._isPlugin && !root._pluginDisabled && !_registeredComponent && Registry.isPluginDownloaded(root._pluginKey)

  // Listen for plugin widget registry changes to force reload — in BOTH
  // directions (real widget when the plugin returns, placeholder when its
  // widget unregisters while the plugin stays installed).
  Connections {
    target: BarWidgetRegistry
    enabled: BarWidgetRegistry.isPluginWidget(root.widgetId)

    function onPluginWidgetRegistryUpdated() {
      root._loadPlaceholder();
    }
  }

  readonly property bool _isPlugin: BarWidgetRegistry.isPluginWidget(widgetId)

  // Values for the bar widget's context names (shared-loader design 3.1,
  // barWidget). Core widgets get them as initial properties, so they are
  // available during Component.onCompleted and registration keys built from
  // screen.name / section / sectionWidgetIndex stay correct. Plugin widgets get
  // them through PluginLoader, which hands over only the names they declare.
  function _contextProps() {
    var props = widgetProps || {};
    return {
      "screen": widgetScreen,
      "widgetId": props.widgetId || "",
      "section": props.section || "",
      "sectionWidgetIndex": props.sectionWidgetIndex || 0,
      "sectionWidgetsCount": props.sectionWidgetsCount || 0
    };
  }

  // PluginWidgetLoader receives this snapshot through pluginContext and owns
  // both initial delivery and updates through syncPluginContext.
  readonly property var _currentContext: _contextProps()

  // The plugin instance this widget is placed as (plugin-instances design, 4).
  // A move can replace the placement API and therefore the loaded widget.
  function _instancePlacement() {
    return {
      "kind": "bar",
      "list": PluginInstances.barList(root.widgetScreen ? root.widgetScreen.name : ""),
      "section": root.section,
      "index": root.sectionIndex
    };
  }

  readonly property var _placedApi: _isPlugin ? PluginInstances.apiFor(root.widgetId.substring(7), _instancePlacement()) : null

  PluginInvocationPlacement {
    api: root._isPlugin ? loader.item?.pluginApi ?? null : null
  }

  // Core widget URLs: file names match widget IDs exactly
  readonly property string _barWidgetsDir: Quickshell.shellDir + "/Modules/Bar/Widgets/"

  function _loadPlaceholder() {
    if (root._pluginUnavailable)
      loader.sourceComponent = placeholderComponent;
  }

  function _loadWidget() {
    if (_isPlugin)
      root._loadPlaceholder();
    else if (_registeredComponent) {
      const url = _barWidgetsDir + root.widgetId + ".qml";
      const props = _contextProps();
      if (PluginLoader.declaredNames(url).includes("pluginApi"))
        props.pluginApi = coreApi;
      loader.setSource(url, props);
    }
  }

  // Placeholder for an installed-but-unloadable plugin's widget
  Component {
    id: placeholderComponent
    PluginPlaceholder {
      size: Math.round(root.barHeight * 0.5)
    }
  }

  PluginWidgetLoader {
    id: loader
    anchors.fill: parent
    asynchronous: true
    active: root._registeredComponent !== null || root._pluginUnavailable
    entryPoint: "barWidget"
    pluginKey: root._isPlugin ? root.widgetId.substring(7) : ""
    pluginSelection: root._isPlugin ? BarWidgetRegistry.getPluginSelection(root.widgetId) : null
    pluginApi: root._placedApi
    pluginContext: root._currentContext
    surfaceHostId: "bar:" + (root.widgetScreen?.name ?? "")
    surfaceHostKind: "bar"
    surfacePlacement: ({
                         output: root.widgetScreen?.name ?? "",
                         edge: root.barPosition,
                         section: root.section,
                         index: root.sectionIndex
                       })

    // All widgets use setSource() so that screen and widget properties
    // are set as initial properties, available during Component.onCompleted.
    Component.onCompleted: root._loadWidget()

    onActiveChanged: {
      if (active)
        root._loadWidget();
    }

    // Unregister when the loaded item is destroyed (Loader deactivated or sourceComponent changed)
    onItemChanged: {
      if (!item) {
        root._unregister();
      }
    }

    onLoaded: {
      if (!item)
        return;

      Logger.d("BarWidgetLoader", "Loading widget", widgetId, "on screen:", widgetScreen.name);

      // Extend widget to fill full bar dimension for extended click areas
      // For horizontal bars: widget fills bar height (content width preserved)
      // For vertical bars: widget fills bar width (content height preserved)
      if (root.isVerticalBar) {
        item.width = Qt.binding(function () {
          return root.barHeight;
        });
      } else {
        item.height = Qt.binding(function () {
          return root.barHeight;
        });
      }

      if (root._isPlugin) {
        // Synchronize values that changed during asynchronous creation too.
        syncPluginContext();
      } else {
        // Apply remaining widget properties (screen is already set as initial prop)
        for (var prop in widgetProps) {
          if (item.hasOwnProperty(prop)) {
            item[prop] = widgetProps[prop];
          }
        }
      }

      // Unregister any previous registration before registering the new instance
      root._unregister();

      // Register and store the key for reliable unregistration
      BarService.registerWidget(widgetScreen.name, section, widgetId, sectionIndex, item);
      root._regScreen = widgetScreen.name;
      root._regSection = section;
      root._regWidgetId = widgetId;
      root._regIndex = sectionIndex;

      // Call custom onLoaded if it exists
      if (item.hasOwnProperty("onLoaded")) {
        item.onLoaded();
      }
    }

    Component.onDestruction: {
      root._unregister();
    }
  }

  // Error handling
  Component.onCompleted: {
    if (!BarWidgetRegistry.hasWidget(widgetId) && !root._pluginUnavailable && !root._pluginDisabled) {
      Logger.w("BarWidgetLoader", "Widget not found in registry:", widgetId);
    }
  }
}
