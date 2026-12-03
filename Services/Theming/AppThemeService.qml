pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/WallpaperSelection.js" as WallpaperSelection
import qs.Commons
import qs.Services.UI

Singleton {
  id: root

  Connections {
    target: WallpaperService

    // When the wallpaper changes, regenerate theme if necessary
    function onWallpaperChanged(screenName, path) {
      root.refreshDesktopWallpaperTheme(screenName);
    }
    function onColorWallpaperChanged(screenName) {
      root.refreshWallpaperTheme(screenName);
    }
  }

  function colorMonitor() {
    return WallpaperSelection.colorMonitor(Settings.data.colorSchemes.monitorForColors, Quickshell.screens);
  }

  function refreshDesktopWallpaperTheme(screenName) {
    if (!WallpaperService.perWorkspace)
      refreshWallpaperTheme(screenName);
  }

  function applySelectedScheme() {
    ColorSchemeService.applyScheme(Settings.data.colorSchemes.predefinedScheme);
  }

  function refreshWallpaperTheme(screenName) {
    // Regenerate only templates when the predefined scheme is already loaded.
    WallpaperSelection.refreshWallpaperTheme(screenName, colorMonitor(), Settings.data.colorSchemes.useWallpaperColors, ColorSchemeService.lastPredefinedSchemeData, {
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

  function generateFromWallpaper() {
    const effectiveMonitor = colorMonitor();
    const wp = WallpaperService.getColorWallpaper(effectiveMonitor);
    if (!wp) {
      Logger.e("AppThemeService", "No wallpaper found for monitor:", effectiveMonitor);
      return;
    }
    const mode = Settings.data.colorSchemes.darkMode ? "dark" : "light";
    TemplateProcessor.processWallpaperColors(wp, mode);
  }

  function generateFromPredefinedScheme(schemeData) {
    Logger.i("AppThemeService", "Generating templates from predefined color scheme");
    const mode = Settings.data.colorSchemes.darkMode ? "dark" : "light";
    const wallpaperPath = WallpaperService.getColorWallpaper(colorMonitor()) || "";
    TemplateProcessor.processPredefinedScheme(schemeData, mode, wallpaperPath);
  }
}
