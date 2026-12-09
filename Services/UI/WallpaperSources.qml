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

  readonly property var activeSource: Sources.resolveActiveSource(entries, Settings.data.wallpaper.source, Settings.store.localDiskSource)

  function sourceForKey(key) {
    return Sources.resolveActiveSource(root.entries, key);
  }

  function selectSource(key) {
    if (!root.sourceForKey(key))
      return false;
    Settings.data.wallpaper.source = key;
    return true;
  }

  function requestSelection(path, screenName, allOutputs, slot, settle) {
    const target = Sources.selectionTarget(screenName, allOutputs, slot);
    if (!target)
      return false;
    return WallpaperOutput.forwardRequest(WallpaperService.changeWallpaper, path, target, settle);
  }

  function setFavorite(path, on, screenName, allOutputs, slot) {
    const target = Sources.selectionTarget(screenName, allOutputs, slot);
    return !!target && WallpaperService.setFavorite(path, on, target.slot, target.screen);
  }
}
