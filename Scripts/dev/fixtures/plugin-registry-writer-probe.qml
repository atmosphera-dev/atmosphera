import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Plugins

ShellRoot {
  id: root
  readonly property string key: "registry-writer-probe"
  property string step: "initial plugin scan"

  SettingsBootstrap {}

  Connections {
    target: Registry
    function onPluginsChanged() {
      if (root.step !== "initial plugin scan" || !Registry.isPluginDownloaded(root.key))
        return;
      root.step = "initial reload";
      Qt.callLater(() => Registry.reloadFromDisk(result => {
        if (result.status !== "reloaded" || !Registry.isPluginEnabled(root.key)) {
          root.fail("fixture did not start enabled");
          return;
        }
        root.step = "disable receipt";
        Registry.setPluginEnabled(root.key, false);
      }));
    }
  }

  Connections {
    target: Registry
    function on_RegistryWritingChanged() {
      if (Registry._registryWriting || root.step !== "disable receipt")
        return;
      root.step = "enable and reload after redundant save";
      console.log("REGISTRY_WRITER_STEP: disabled write acknowledged; queue redundant save");
      Registry.save();
      // Cross the queued writer dispatch before making the next real change.
      // Otherwise it could be folded into the redundant save by callLater.
      Qt.callLater(() => Qt.callLater(() => {
        Registry.setPluginEnabled(root.key, true);
        Registry.reloadFromDisk(result => {
          if (result.status !== "reloaded" || !Registry.isPluginEnabled(root.key)) {
            root.fail("reload did not observe the second mutation");
            return;
          }
          console.log("REGISTRY_WRITER_PASS: reload observed the enabled state");
          Qt.exit(0);
        });
      }));
    }
  }

  function fail(message) {
    console.error("REGISTRY_WRITER_FAIL: " + message);
    Qt.exit(2);
  }

  Timer {
    interval: 8000
    running: true
    onTriggered: root.fail("timed out waiting for " + root.step)
  }
}
