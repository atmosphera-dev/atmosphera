pragma Singleton

import QtQuick
import "../../Helpers/WallpaperOutput.js" as WallpaperOutput
import "../../Helpers/WallpaperSources.js" as Sources
import qs.Commons
import qs.Services.Plugins as Plugins

QtObject {
  id: root

  readonly property var entries: {
    void root._revision;
    return Sources.wallpaperSources(Plugins.Registry.installedPlugins, Plugins.Registry.pluginStates, Plugins.Registry.unsupportedPlugins);
  }
  // The two native views remain until their planned cutover/removal.
  readonly property var menu: [
    {
      key: "local",
      name: I18n.tr("common.local"),
      icon: "folder"
    },
    ...entries,
    {
      key: "wallhaven",
      name: I18n.tr("wallpaper.panel.source-wallhaven"),
      icon: "cloud"
    }
  ]
  readonly property Connections _registryChanges: Connections {
    target: Plugins.Registry
    function onPluginsChanged() {
      // Enablement can change in place without replacing the states object.
      root._revision++;
    }
  }
  property int _revision: 0

  function resolveActiveSource(saved) {
    return Sources.resolveActiveSource(root.entries, saved);
  }

  function requestSelection(path, screenName, allOutputs, slot, settle) {
    const target = Sources.selectionTarget(screenName, allOutputs, slot);
    if (!target)
      return false;
    return WallpaperOutput.forwardRequest(WallpaperService.changeWallpaper, path, target, settle);
  }
}
