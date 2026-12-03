import QtQuick
import Quickshell
import Quickshell.Wayland

Item {
  id: root
  required property var pluginApi
  property ShellScreen output: null
  property alias panel: layerWindow
  property alias floating: floatingWindow
  property alias panelItem: layerAnchor
  property alias floatingItem: floatingAnchor

  PanelWindow {
    id: layerWindow
    objectName: "m4b-panel"
    WlrLayershell.namespace: "m4b-panel"
    WlrLayershell.layer: WlrLayer.Overlay
    exclusionMode: ExclusionMode.Ignore
    screen: root.output
    visible: false
    implicitWidth: 420
    implicitHeight: 300
    anchors.top: true
    anchors.left: true
    margins.top: 80
    margins.left: 60

    Rectangle {
      id: layerAnchor
      objectName: "m4b-panel-anchor"
      anchors.centerIn: parent
      width: 64
      height: 34
      color: "tomato"

      Rectangle {
        id: refusedItem
        objectName: "m4b-refused-mount"
        anchors.fill: parent
        color: "transparent"
        readonly property QtObject _pluginViewFeedback: QtObject {
          function accepts(api, item): bool {
            return false;
          }
        }
      }
    }
  }

  FloatingWindow {
    id: floatingWindow
    objectName: "m4b-floating"
    title: "M4b floating fixture"
    screen: root.output
    visible: false
    implicitWidth: 420
    implicitHeight: 300

    Rectangle {
      id: floatingAnchor
      objectName: "m4b-floating-anchor"
      anchors.centerIn: parent
      width: 64
      height: 34
      color: "steelblue"
    }
  }

  function operate(kind, step): bool {
    const window = kind === "panel" ? layerWindow : floatingWindow;
    const item = kind === "panel" ? layerAnchor : floatingAnchor;
    const other = kind === "panel" ? floatingAnchor : layerAnchor;
    switch (step) {
    case "open":
      window.visible = true;
      return true;
    case "close":
      window.visible = false;
      return true;
    case "toast":
      return pluginApi.showToast(item, {
                                   kind: "notice",
                                   title: "M4b " + kind + " toast"
                                 });
    case "tip":
      return pluginApi.showTooltip(item, "M4b " + kind + " tip", {
                                     delayMs: 0,
                                     side: "bottom"
                                   });
    case "pending":
      return pluginApi.showTooltip(item, "M4b pending tip", {
                                     delayMs: 10000
                                   });
    case "hide":
      return pluginApi.hideTooltip(item, item, {
                                     immediate: true
                                   });
    case "update":
      return pluginApi.updateTooltip(item, "M4b " + kind + " updated", item);
    case "foreign-show":
      return pluginApi.showTooltip(item, "M4b foreign tip", {
                                     anchor: other,
                                     delayMs: 0
                                   });
    case "foreign-update":
      return pluginApi.updateTooltip(item, "M4b foreign tip", other);
    case "foreign-hide":
      return pluginApi.hideTooltip(item, other, {
                                     immediate: true
                                   });
    case "refused":
      return pluginApi.showToast(refusedItem, {
                                   kind: "notice",
                                   title: "M4b leaked toast"
                                 }) || pluginApi.showTooltip(refusedItem, "M4b leaked tip", {
                                                               delayMs: 0
                                                             });
    default:
      return false;
    }
  }
}
