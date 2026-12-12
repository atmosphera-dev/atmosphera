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
  readonly property Connections _registryChanges: Connections {
    target: Plugins.Registry
    function onPluginsChanged() {
      // Enablement can change in place without replacing the states object.
      root._revision++;
    }
  }
  property int _revision: 0

  readonly property var activeSource: Sources.resolveActiveSource(entries, Settings.data.wallpaper.source, Settings.store.localDiskSource)
  readonly property var settingsManifest: Sources.sourceSettingsManifest(activeSource, Plugins.Registry.installedPlugins)

  function openSettings(screen) {
    const popup = PanelService.getPluginPopupMenuWindow(screen);
    return !!popup && Sources.openSourceSettings(() => root.settingsManifest, (manifest, current) => BarService.openPluginSettingsIn(popup, screen, manifest, current));
  }

  function sourceForKey(key) {
    return Sources.resolveActiveSource(root.entries, key);
  }

  function selectSource(key) {
    if (!root.sourceForKey(key))
      return false;
    Settings.data.wallpaper.source = key;
    return true;
  }

  function requestSelection(path, explicitTarget, screenName, allOutputs, slot, settle) {
    const target = Sources.selectionTarget(screenName, allOutputs, slot);
    if (!target)
      return false;
    if (!Sources.acceptsPanelTarget(target, explicitTarget)) {
      Qt.callLater(settle, {
                     ok: false,
                     reason: "target-conflict"
                   });
      return true;
    }
    if (explicitTarget?.scope === "output")
      target.scope = "output";
    return WallpaperOutput.forwardRequest(WallpaperService.changeWallpaper, path, target, settle);
  }

  function setFavorite(path, on, screenName, allOutputs, slot) {
    if (!on)
      return WallpaperService.setFavorite(path, false);
    const target = Sources.selectionTarget(screenName, allOutputs, slot);
    return !!target && WallpaperService.setFavorite(path, on, target.slot, target.screen);
  }
}
