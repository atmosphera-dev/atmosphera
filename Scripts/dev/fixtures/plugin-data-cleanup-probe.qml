import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Plugins

ShellRoot {
  id: root

  SettingsBootstrap {}

  Window {
    id: surface
    width: 240
    height: 120
    visible: true
    title: "Plugin data cleanup regression"
  }

  Component.onCompleted: Service.pluginContainer = surface.contentItem

  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      const key = "data-target";
      if (!Service.getPluginAPI(key)?.mainInstance?.pluginApi)
        return;
      stop();
      Service.uninstallPlugin(key, (success, error) => {
        if (success || error?.messageKey !== "panels.plugins.store-cleanup-pending" || Registry.isPluginDownloaded(key) || Service.isPluginLoaded(key) || Service.resolvePluginTarget(key, false).key || Service.resolvePluginTarget(key, false, true).key !== key) {
          console.error("PLUGIN_DATA_CLEANUP_FAIL:", success, error);
          Qt.exit(2);
          return;
        }
        console.log("PLUGIN_DATA_CLEANUP_PASS: reported failure with retired selection");
        Qt.exit(0);
      });
    }
  }
}
