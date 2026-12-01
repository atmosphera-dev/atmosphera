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
    title: "Plugin data directory regression"
  }

  Component.onCompleted: Service.pluginContainer = surface.contentItem

  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      const keys = ["data-target", "data-control"];
      const apis = keys.map(key => Service.getPluginAPI(key)?.mainInstance?.pluginApi);
      if (apis.some(api => !api))
        return;
      const valid = apis.every((api, index) => api.dataDir === Settings.configDir + "plugins/" + keys[index] + "/data");
      if (valid)
        console.log("PLUGIN_DATA_DIR_PASS: api");
      else
        console.error("PLUGIN_DATA_DIR_FAIL: expected dataDir on both Main APIs");
      Qt.exit(valid ? 0 : 2);
    }
  }
}
