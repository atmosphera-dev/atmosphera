pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Wayland

import qs.Commons
import qs.Modules.MainScreen
import qs.Services.UI

// ------------------------------
// MainScreen for each screen (manages bar + all panels)
// Wrapped in Loader to optimize memory - only loads when screen needs it
Variants {
  model: Quickshell.screens
  delegate: Item {
    id: windowItem
    required property ShellScreen modelData

    property bool shouldBeActive: {
      if (!modelData || !modelData.name) {
        return false;
      }

      let shouldLoad = true;
      if (!Settings.data.general.allowPanelsOnScreenWithoutBar) {
        // Check if bar is configured for this screen
        var monitors = Settings.data.bar.monitors || [];
        shouldLoad = monitors.length === 0 || monitors.includes(modelData?.name);
      }

      if (shouldLoad) {
        Logger.d("AllScreens", "Screen activated: ", modelData?.name);
      }
      return shouldLoad;
    }

    property bool windowLoaded: false

    // Hot corners: one Overlay surface per configured corner, on every screen
    // whether or not it shows a bar. Nothing is created for empty corners.
    Instantiator {
      model: ScreenZonesService.cornerZonesForScreen(windowItem.modelData?.name || "")
      delegate: HotCornerWindow {
        required property var modelData
        screen: windowItem.modelData
        zone: modelData
      }
    }

    // Main Screen loader - Bar and panels backgrounds
    Loader {
      id: windowLoader
      active: parent.shouldBeActive
      asynchronous: false

      property ShellScreen loaderScreen: modelData

      onLoaded: {
        // Signal that window is loaded so exclusion zone can be created
        parent.windowLoaded = true;
      }

      sourceComponent: MainScreen {
        screen: windowLoader.loaderScreen
      }
    }

    // Bar content in separate windows to prevent fullscreen redraws
    // Note: Window stays alive when bar is hidden (visible=false) to avoid
    // rapid Wayland surface destruction/creation that can crash compositors.
    // Content is debounce-unloaded inside BarContentWindow.
    Loader {
      active: {
        if (!parent.windowLoaded || !parent.shouldBeActive)
          return false;

        // Position "none": bar has no edge to attach to — skip rendering
        if (Settings.getBarPositionForScreen(modelData?.name) === "none")
          return false;

        // Check if bar is configured for this screen
        var monitors = Settings.data.bar.monitors || [];
        return monitors.length === 0 || monitors.includes(modelData?.name);
      }
      asynchronous: false

      sourceComponent: BarContentWindow {
        screen: modelData
      }

      onLoaded: {
        Logger.d("AllScreens", "BarContentWindow created for", modelData?.name);
      }
    }

    // BarTriggerZone - thin invisible zone to reveal hidden bar
    // Always loaded when auto-hide is enabled (it's just 1px, no performance impact)
    Loader {
      active: {
        if (!parent.windowLoaded || !parent.shouldBeActive)
          return false;
        if (!BarService.effectivelyVisible)
          return false;
        if (Settings.getBarDisplayModeForScreen(modelData?.name) !== "auto_hide")
          return false;

        // Check if bar is configured for this screen
        var monitors = Settings.data.bar.monitors || [];
        return monitors.length === 0 || monitors.includes(modelData?.name);
      }
      asynchronous: false

      sourceComponent: BarTriggerZone {
        screen: modelData
      }

      onLoaded: {
        Logger.d("AllScreens", "BarTriggerZone created for", modelData?.name);
      }
    }

    // BarExclusionZone - created after MainScreen has fully loaded
    // Note: Exclusion zone should NOT be affected by hideOnOverview setting.
    // When bar is hidden during overview, the exclusion zone should remain to prevent
    // windows from moving into the bar area. Auto-hide is handled by the component
    // itself via ExclusionMode.Ignore/Auto.
    Repeater {
      model: {
        var pos = Settings.getBarPositionForScreen(windowItem.modelData?.name);
        if (pos === "none")
          return [];
        return Settings.data.bar.barType === "framed" ? ["top", "bottom", "left", "right"] : [pos];
      }
      delegate: Loader {
        id: exclusionLoader
        required property string modelData
        active: {
          if (!windowItem.windowLoaded || !windowItem.shouldBeActive)
            return false;

          // Check if bar is configured for this screen
          var monitors = Settings.data.bar.monitors || [];
          return monitors.length === 0 || monitors.includes(windowItem.modelData?.name);
        }
        asynchronous: false

        sourceComponent: BarExclusionZone {
          screen: windowItem.modelData
          edge: exclusionLoader.modelData
        }

        onLoaded: {
          Logger.d("AllScreens", "BarExclusionZone (" + modelData + ") created for", windowItem.modelData?.name);
        }
      }
    }

    // PopupMenuWindow - reusable popup window for both tray menus and context menus
    // Stays alive when bar is hidden to avoid Wayland surface churn crashes.
    // PopupMenuWindow manages its own visibility internally.
    Loader {
      id: popupLoader
      // A desktop placement can remain on an output where MainScreen is disabled.
      active: windowItem.shouldBeActive || legacyAvailable || desktopAvailable
      readonly property bool desktopAvailable: {
        if (!Settings.data.desktopWidgets.enabled || !windowItem.modelData?.name)
          return false;
        const owner = DesktopWidgetRegistry.ownerForScreen(windowItem.modelData.name);
        return DesktopWidgetRegistry.getWidgetsForMonitor(owner).length > 0;
      }
      readonly property bool legacyAvailable: {
        // Desktop widgets edit mode needs popup window on ALL screens
        if (DesktopWidgetRegistry.editMode && Settings.data.desktopWidgets.enabled) {
          return true;
        }

        // Normal bar-based condition
        if (!parent.windowLoaded || !parent.shouldBeActive)
          return false;

        // Check if bar is configured for this screen
        var monitors = Settings.data.bar.monitors || [];
        return monitors.length === 0 || monitors.includes(modelData?.name);
      }
      asynchronous: false

      sourceComponent: PopupMenuWindow {
        shellScreen: windowItem.modelData
        legacyAvailable: popupLoader.legacyAvailable
      }

      onLegacyAvailableChanged: {
        if (legacyAvailable && item)
          PanelService.popupMenuWindowRegistered(windowItem.modelData);
      }
      onLoaded: {
        Logger.d("AllScreens", "PopupMenuWindow created for", modelData?.name);
      }
    }
  }
}
