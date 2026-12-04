import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI

Item {
  id: root

  required property string widgetId
  required property var widgetScreen
  required property var widgetProps
  property rect menuWorkArea: Qt.rect(0, 0, widgetScreen?.width ?? 0, widgetScreen?.height ?? 0)
  property var tooltipApi: null

  readonly property PluginViewPresentation _pluginPresentation: PluginViewPresentation {
    view: loader.item as Item
    api: root._placedApi
    screen: root.widgetScreen
    placementKey: root.listSection + ":" + root.sectionIndex + ":" + root.widgetId
    workArea: root.menuWorkArea
  }
  // Shortcut list the widget is placed in ("left" or "right"); the placement
  // of a plugin instance (plugin-instances design, 4).
  property string listSection: ""

  property string section: widgetProps && widgetProps.section || ""
  property int sectionIndex: widgetProps && widgetProps.sectionWidgetIndex || 0

  // Don't reserve space unless the loaded widget is really visible
  implicitWidth: getImplicitSize(loader.item, "implicitWidth")
  implicitHeight: getImplicitSize(loader.item, "implicitHeight")

  function getImplicitSize(item, prop) {
    return (item && item.visible) ? item[prop] : 0;
  }

  readonly property bool _isPlugin: ControlCenterWidgetRegistry.isPluginWidget(widgetId)

  // The component registered under this id, re-evaluated whenever the registry
  // publishes a change (plugin registered, re-registered or unregistered).
  readonly property var _registeredComponent: ControlCenterWidgetRegistry.getWidget(widgetId)

  // Context for a plugin widget: the placement's widgetProps plus the screen.
  // PluginLoader hands over only the names the entry file declares.
  function _pluginContext() {
    var ctx = {
      "screen": widgetScreen
    };
    var props = widgetProps || {};
    for (var key in props)
      ctx[key] = props[key];
    return ctx;
  }

  readonly property var _currentContext: _pluginContext()
  on_CurrentContextChanged: {
    if (_isPlugin)
      _repointInstanceApi();
  }

  // The plugin instance this widget is placed as. A move changes the placement,
  // so the loaded widget is handed the api of its new place.
  function _instancePlacement() {
    return {
      "kind": "controlCenter",
      "section": root.listSection,
      "index": root.sectionIndex
    };
  }

  readonly property var _placedApi: _isPlugin ? PluginInstances.apiFor(root.widgetId.substring(7), _instancePlacement()) : null
  on_PlacedApiChanged: _repointInstanceApi()

  function _repointInstanceApi() {
    if (!loader.item || !("pluginApi" in loader.item))
      return;
    if (loader.item.pluginApi !== _placedApi)
      loader.item.pluginApi = _placedApi;
  }

  onListSectionChanged: _repointInstanceApi()

  PluginInvocationPlacement {
    api: root._isPlugin ? loader.item?.pluginApi ?? null : null
  }

  Binding {
    target: loader.item
    property: "tooltipApi"
    value: root.tooltipApi
    when: !root._isPlugin && !!loader.item && loader.item.hasOwnProperty("tooltipApi")
  }

  PluginWidgetLoader {
    id: loader
    anchors.fill: parent
    asynchronous: false
    entryPoint: "controlCenterWidget"
    pluginKey: root._isPlugin ? root.widgetId.substring(7) : ""
    pluginSelection: root._isPlugin ? ControlCenterWidgetRegistry.getPluginSelection(root.widgetId) : null
    pluginApi: root._placedApi
    pluginContext: root._currentContext
    surfaceHostId: "control-center:" + (root.widgetScreen?.name ?? "")
    surfaceHostKind: "control-center"
    surfacePlacement: ({
                         output: root.widgetScreen?.name ?? "",
                         group: root.listSection,
                         index: root.sectionIndex
                       })

    // Core widgets use sourceComponent; plugin widgets use setSource() so the
    // context names the entry file declares are set from the first binding evaluation.
    Component.onCompleted: {
      if (!root._isPlugin) {
        sourceComponent = Qt.binding(function () {
          return ControlCenterWidgetRegistry.getWidget(widgetId);
        });
      }
    }

    onLoaded: {
      if (!item)
        return;

      if (root._isPlugin) {
        syncPluginContext();
        root._repointInstanceApi();
      } else {
        // Apply properties to loaded widget
        for (var prop in widgetProps) {
          if (item.hasOwnProperty(prop)) {
            item[prop] = widgetProps[prop];
          }
        }

        // Set screen property
        if (item.hasOwnProperty("screen")) {
          item.screen = widgetScreen;
        }
      }

      // Call custom onLoaded if it exists
      if (item.hasOwnProperty("onLoaded")) {
        item.onLoaded();
      }
    }

    Component.onDestruction: {
      // Explicitly clear references
      widgetProps = null;
    }
  }

  // Error handling
  Component.onCompleted: {
    if (!ControlCenterWidgetRegistry.hasWidget(widgetId))
      Logger.w("ControlCenterWidgetLoader", "Widget not found in registry (waiting for registration):", widgetId);
  }
}
