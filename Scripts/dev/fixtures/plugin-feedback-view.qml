import QtQuick
import qs.Services.UI

Rectangle {
  id: root
  required property var pluginApi
  property var screen
  property string label: "Native feedback"
  property int entered: 0
  property int clicked: 0
  implicitWidth: 85
  implicitHeight: 34
  color: "steelblue"

  MouseArea {
    id: hit
    anchors.fill: parent
    hoverEnabled: true
    onEntered: {
      root.entered++;
      if (typeof root.pluginApi.showTooltip === "function")
        root.pluginApi.showTooltip(root, root.label, {
                                     anchor: hit
                                   });
      else
        TooltipService.show(hit, root.label, root.pluginApi.layoutFor(root)?.tooltipDirection);
    }
    onExited: {
      if (typeof root.pluginApi.hideTooltip === "function")
        root.pluginApi.hideTooltip(root, hit);
      else
        TooltipService.hide(hit);
    }
    onClicked: {
      root.clicked++;
      if (typeof root.pluginApi.showToast === "function")
        root.pluginApi.showToast(root, {
                                   kind: "notice",
                                   title: root.label
                                 });
      else
        ToastService.showNotice(root.label);
    }
  }
}
