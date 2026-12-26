pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/WallpaperSelection.js" as WallpaperSelection
import qs.Commons
import qs.Services.UI

Singleton {
  id: root

  // A wallpaper changed, with the theme generation this change started, 0 if none.
  signal wallpaperThemed(string screenName, string path, int generation)

  // Changes of this turn that are not announced yet
  property var _changes: []

  Connections {
    target: WallpaperService

    // When the wallpaper changes, regenerate theme if necessary
    function onWallpaperChanged(screenName, path) {
      root._changes = root._changes.concat([
                                             {
                                               screenName: screenName,
                                               path: path,
                                               generation: root.refreshDesktopWallpaperTheme(screenName)
                                             }
                                           ]);
      // With a wallpaper per workspace, the change of colors follows in the same turn.
      Qt.callLater(root.announceChanges);
    }
    function onColorWallpaperChanged(screenName) {
      const generation = root.refreshWallpaperTheme(screenName);
      root._changes = root.withGeneration(root._changes, screenName, generation);
    }
  }

  function withGeneration(changes, screenName, generation) {
    return changes.map(change => change.screenName === screenName ? Object.assign({}, change, {
                                                                                    generation: generation
                                                                                  }) : change);
  }

  function announceChanges() {
    const changes = _changes;
    _changes = [];
    for (const change of changes)
      wallpaperThemed(change.screenName, change.path, change.generation);
  }

  function colorMonitor() {
    return WallpaperSelection.colorMonitor(Settings.data.colorSchemes.monitorForColors, Quickshell.screens);
  }

  function refreshDesktopWallpaperTheme(screenName) {
    return WallpaperService.perWorkspace ? 0 : refreshWallpaperTheme(screenName);
  }

  function applySelectedScheme() {
    ColorSchemeService.applyScheme(Settings.data.colorSchemes.predefinedScheme);
  }

  function refreshWallpaperTheme(screenName) {
    // Regenerate only templates when the predefined scheme is already loaded.
    return WallpaperSelection.refreshWallpaperTheme(screenName, colorMonitor(), Settings.data.colorSchemes.useWallpaperColors, ColorSchemeService.lastPredefinedSchemeData, {
                                                      wallpaper: root.generateFromWallpaper,
                                                      templates: root.generateFromPredefinedScheme,
                                                      scheme: root.applySelectedScheme
                                                    });
  }

  Connections {
    target: Settings.data.colorSchemes
    function onDarkModeChanged() {
      Logger.d("AppThemeService", "Detected dark mode change");
      generate();
    }
    function onMonitorForColorsChanged() {
      if (Settings.data.colorSchemes.useWallpaperColors) {
        Logger.d("AppThemeService", "Monitor for colors changed to:", Settings.data.colorSchemes.monitorForColors);
        generateFromWallpaper();
      }
    }
    function onGenerationMethodChanged() {
      Logger.d("AppThemeService", "Generation method changed to:", Settings.data.colorSchemes.generationMethod);
      generate();
    }
  }

  // PUBLIC FUNCTIONS
  function init() {
    Logger.i("AppThemeService", "Service started");
  }

  function generate() {
    if (Settings.data.colorSchemes.useWallpaperColors) {
      generateFromWallpaper();
    } else {
      // applyScheme will trigger template generation via schemeReader.onLoaded
      ColorSchemeService.applyScheme(Settings.data.colorSchemes.predefinedScheme);
    }
  }

  // Both return the number of the generation, 0 if there is none.
  function generateFromWallpaper() {
    const effectiveMonitor = colorMonitor();
    const wp = WallpaperService.getColorWallpaper(effectiveMonitor);
    if (!wp) {
      Logger.e("AppThemeService", "No wallpaper found for monitor:", effectiveMonitor);
      return 0;
    }
    const mode = Settings.data.colorSchemes.darkMode ? "dark" : "light";
    return TemplateProcessor.processWallpaperColors(wp, mode);
  }

  function generateFromPredefinedScheme(schemeData) {
    Logger.i("AppThemeService", "Generating templates from predefined color scheme");
    const mode = Settings.data.colorSchemes.darkMode ? "dark" : "light";
    const wallpaperPath = WallpaperService.getColorWallpaper(colorMonitor()) || "";
    return TemplateProcessor.processPredefinedScheme(schemeData, mode, wallpaperPath);
  }
}
