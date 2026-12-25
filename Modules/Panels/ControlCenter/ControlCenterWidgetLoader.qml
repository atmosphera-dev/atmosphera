import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

Item {
  id: root

  required property string widgetId
  required property var widgetScreen
  required property var widgetProps
  property rect menuWorkArea: Qt.rect(0, 0, widgetScreen?.width ?? 0, widgetScreen?.height ?? 0)
  property var tooltipApi: null

  readonly property PluginViewPresentation _pluginPresentation: PluginViewPresentation {
    view: loader.item as Item
    api: loader.mountedApi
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
  // A move can replace the placement API and therefore the loaded widget.
  function _instancePlacement() {
    return {
      "kind": "controlCenter",
      "section": root.listSection,
      "index": root.sectionIndex
    };
  }

  PluginInvocationPlacement {
    api: root._isPlugin ? loader.item?.pluginApi ?? null : null
  }

  Binding {
    target: loader.item
    property: "tooltipApi"
    value: root.tooltipApi
    when: !root._isPlugin && !!loader.item && loader.item.hasOwnProperty("tooltipApi")
  }

  Component {
    id: placeholderComponent
    PluginPlaceholder {}
  }

  PluginWidgetLoader {
    id: loader
    anchors.fill: parent
    asynchronous: false
    entryPoint: "controlCenterWidget"
    pluginEntry: root._isPlugin ? PluginInstances.resolveEntry(root.widgetId.substring(7), entryPoint, root._instancePlacement()) : null
    pluginContext: root._currentContext
    failureSign: placeholderComponent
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
