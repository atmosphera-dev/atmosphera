import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Background
import qs.Modules.LockScreen
import qs.Services.Compositor
import qs.Services.Locker
import qs.Services.Theming
import qs.Services.UI

ShellRoot {
  id: root

  readonly property string monitor: Quickshell.env("MW_TEST_OUTPUT") || Quickshell.screens[0]?.name || ""
  readonly property var panel: background.instances.find(loader => loader.modelData.name === monitor)?.item
  readonly property string pool: Quickshell.env("MW_TEST_POOL")
  property string applied: ""
  property string presented: ""
  property bool configured: false
  property int colorUpdates: 0
  property var routeSettlements: []

  function recordRouteSettlement(tag, result) {
    routeSettlements = routeSettlements.concat(`${tag}:${result.state}:${result.detail.code || ""}`);
  }

  Background {
    id: background
  }

  LockWallpaper {
    id: lockReader
    cacheFile: Settings.cacheDir + "wallpapers.json"
    darkMode: Settings.data.colorSchemes.darkMode
    useSolidColor: false
    solidColor: "#000000"
  }

  Component {
    id: client
    Window {
      width: 320
      height: 200
      visible: true

      LockScreenBackground {
        id: lockPictureItem
        anchors.fill: parent
        screen: Quickshell.screens.find(output => output.name === root.monitor)
        wallpaperProvider: lockReader
      }

      function lockPicture(): string {
        return lockPictureItem.imageState === "ready" && lockPictureItem.resolvedWallpaperPath ? lockPictureItem.requestedWallpaperPath : "";
      }
    }
  }

  property var clients: []

  Component.onCompleted: {
    ImageCacheService.init();
    WallpaperService.init();
    AppThemeService.init();
  }

  Connections {
    target: WallpaperService
    ignoreUnknownSignals: true // The same fixture runs against the pre-feature tree.
    function onColorWallpaperChanged(screenName) {
      if (screenName === root.monitor)
        root.colorUpdates++;
    }
    function onWallpaperProcessingComplete(screenName, path, cachedPath) {
      if (screenName === root.monitor && cachedPath)
        root.presented = path;
    }
  }

  IpcHandler {
    target: "wallpaperWorkspaces"
    function status(): string {
      const wallpaper = Settings.data.wallpaper;
      const drawer = root.panel?.currentWallpaper?.parent?.parent;
      const offset = drawer?.parent && drawer.width > 0 ? drawer.mapToItem(drawer.parent, drawer.width / 2, drawer.height / 2).x - drawer.width / 2 : null;
      return JSON.stringify({
                              ready: Settings.isLoaded && WallpaperService.isInitialized && ImageCacheService.initialized && !!drawer,
                              niri: CompositorService.isNiri,
                              enabled: wallpaper.parallax?.enabled ?? false,
                              shift: offset,
                              workspaceIndex: CompositorService.snapshot.workspaces.find(row => row.output === root.monitor && row.isActive)?.idx ?? -1,
                              routeSettlements: root.routeSettlements,
                              active: WallpaperService.getWallpaper(root.monitor),
                              applied: root.applied,
                              presented: root.presented,
                              lock: root.clients.find(client => client.title === "mw-lock")?.lockPicture() ?? "",
                              color: String(AtmoColor.mPrimary),
                              colorSource: WallpaperService.getColorWallpaper ? WallpaperService.getColorWallpaper(root.monitor) : WallpaperService.getWallpaper(root.monitor),
                              colorUpdates: root.colorUpdates,
                              poolSize: root.configured ? WallpaperService.getWallpapersList(root.monitor).length : 0
                            });
    }
    function configure(): void {
      const wallpaper = Settings.data.wallpaper;
      wallpaper.transitionType = ["none"];
      wallpaper.skipStartupTransition = true;
      wallpaper.useOriginalImages = true;
      wallpaper.directory = root.pool;
      if (wallpaper.workspaceMode !== undefined)
        wallpaper.workspaceMode = "perWorkspace";
      if (wallpaper.parallax) {
        wallpaper.parallax.amount = 80;
        wallpaper.parallax.duration = 0;
        wallpaper.parallax.zoom = 1;
        wallpaper.parallax.autoZoom = false;
        wallpaper.parallax.enabled = true;
      }
      Settings.data.colorSchemes.monitorForColors = root.monitor;
      Settings.data.colorSchemes.useWallpaperColors = true;
      root.configured = true;
    }
    function window(title: string): void {
      root.clients.push(client.createObject(root, {
                                              title
                                            }));
    }
    function apply(path: string): void {
      root.applied = "";
      WallpaperService.changeWallpaper(path, root.monitor, undefined, (ok, screens) => {
        root.applied = ok && screens.includes(root.monitor) ? path : "rejected";
      });
    }
    function rotate(): void {
      Settings.data.wallpaper.automationEnabled = true;
      WallpaperService.setRandomWallpaper(root.monitor, true);
    }
    function share(): void {
      Settings.data.wallpaper.workspaceMode = "shared";
    }
    function replaceDuringModeChange(path: string): void {
      const slot = Settings.data.colorSchemes.darkMode ? "dark" : "light";
      WallpaperService.changeWallpaper("solid://#010203", root.monitor, slot, null, null, result => {
        root.recordRouteSettlement("old", result);
        WallpaperService.changeWallpaper(path, root.monitor, slot, null, null, replacement => root.recordRouteSettlement("new", replacement));
      });
      Settings.data.wallpaper.workspaceMode = "perWorkspace";
    }
    function stop(): void {
      Qt.quit();
    }
  }

  Timer {
    interval: 150000
    running: true
    onTriggered: Qt.exit(2)
  }
}
