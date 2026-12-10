import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Plugins

ShellRoot {
  id: root
  readonly property string mode: Quickshell.env("WALLPAPER_RETRY_MODE")
  readonly property string source: Registry.builtinSourceUrl
  readonly property string builtinKey: Registry.generateCompositeKey("builtin-wallpapers", source)
  readonly property string localKey: Registry.generateCompositeKey("local-disk", source)
  property bool saved: false

  SettingsBootstrap {}

  FileView {
    id: profile
    path: Settings.configDir + "plugins.json"
    blockLoading: true
  }

  function checkProfile() {
    if (!Registry.initialProfileReady || !Settings.isLoaded)
      return;
    const control = "retry-unrelated";
    if (mode !== "retry" && !saved) {
      if (!Registry.isPluginDownloaded(root.builtinKey) || !Registry.isPluginDownloaded(root.localKey) || !Registry.isPluginDownloaded(control))
        return;
      if (mode === "explicit-disable")
        Registry.setPluginEnabled(root.localKey, false);
      Registry.setPluginEnabled(control, true);
      saved = true;
    }
    profile.reload();
    const disk = JSON.parse(profile.text());
    if (!disk.states[control]?.enabled || (mode === "retry" && disk.version !== 7))
      return;
    const reported = [disk.version, Registry.isPluginEnabled(root.builtinKey), Registry.isPluginEnabled(root.localKey), disk.states[root.builtinKey]?.enabled ?? null, disk.states[root.localKey]?.enabled ?? null];
    console.info("WALLPAPER_RETRY_RESULT: " + JSON.stringify(reported));
    Qt.exit(0);
  }

  Timer {
    interval: 100
    running: true
    repeat: true
    onTriggered: root.checkProfile()
  }
  Timer {
    interval: 15000
    running: true
    onTriggered: Qt.exit(2)
  }
}
