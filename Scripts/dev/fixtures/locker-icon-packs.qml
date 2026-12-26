import QtQuick
import Quickshell
import qs.Services.UI

// Placed beside the installed LockSession, which is loaded unchanged. Prints
// what the locker's icons resolve to, each time that changes.
ShellRoot {
  Loader {
    source: Quickshell.shellDir + "/LockSession.qml"
  }

  Connections {
    target: IconRegistry
    function onResolvedChanged() {
      const dirs = {};
      const icons = {};
      const fonts = {};
      for (const key of Object.keys(IconRegistry.iconSets)) {
        dirs[key] = IconRegistry.iconSets[key].dir;
        fonts[key] = String(IconRegistry.iconSets[key]._fontLoader?.source ?? "");
      }
      for (const name of Object.keys(IconRegistry.resolved))
        icons[name] = IconRegistry.resolved[name]?.source ?? "";
      console.info("ICON_PACKS " + JSON.stringify({
                                                    dirs: dirs,
                                                    icons: icons,
                                                    fonts: fonts
                                                  }));
    }
  }
}
