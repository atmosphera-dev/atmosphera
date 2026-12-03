import QtQuick
import "../../../Services/Plugins/PluginViewLayout.js" as ViewLayout
import qs.Services.Plugins

PluginViewFeedback {
  id: root
  api: root.facade

  readonly property QtObject facade: QtObject {
    function showTooltip(item, content, options): bool {
      return ViewLayout.showTooltip(root.facade, item, content, options);
    }

    function hideTooltip(item, anchor = null, options = null): bool {
      return ViewLayout.hideTooltip(root.facade, item, anchor, options);
    }
  }
}
