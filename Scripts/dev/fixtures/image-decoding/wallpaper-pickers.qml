import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.SetupWizard
import qs.Modules.Panels.Wallpaper
import qs.Services.Actions
import qs.Services.Session
import qs.Services.UI
import qs.Widgets

ShellRoot {
  id: root
  readonly property var outputScreen: Quickshell.screens[0]
  readonly property var modelData: outputScreen
  readonly property string inputs: Quickshell.env("IMAGE_FIXTURES")
  readonly property string monitor: outputScreen.name
  readonly property string secondMonitor: Quickshell.screens.find(screen => screen.name !== monitor)?.name ?? ""
  readonly property string poolImage: inputs + "/pool/same #%.png"
  readonly property string lightImage: inputs + "/frame-1.png"
  readonly property string otherImage: inputs + "/frame-2.png"
  readonly property var gallery: panel.contentItem?.screenRepeater.itemAt(0)
  readonly property var action: ActionRegistry.actions.find(row => row.key === "core/wallpaper-carousel")
  property int phase: 0
  property int ticks: 0
  property var snapshots: ({})
  property var replies: ({})
  property var applied: ({})
  property string highlighted: ""
  property bool lightSeeded: false
  property bool secondSeeded: false
  property var monitorScope: ({})
  property bool initialized: false
  property bool favoriteRequested: false
  property var wizardBeforeFavorite: []
  property var wizardRecursive: []
  property var wizardDirectoryClear: ({})
  property var invalidAppearance: ({})
  property var search: ({})

  function findChild(item, type) {
    if (item instanceof type)
      return item;
    for (const child of item?.children ?? []) {
      const found = findChild(child, type);
      if (found)
        return found;
    }
    return null;
  }

  function paths(model, role) {
    const result = [];
    for (let i = 0; i < (model?.count ?? 0); i++) {
      const row = model.get(i);
      if (!row.isDirectory)
        result.push(row[role]);
    }
    return [...new Set(result)];
  }

  function snapshot(name) {
    const view = carousel.item?._currentView;
    snapshots[name] = {
      panel: paths(gallery?.gridView.model, "path"),
      wizard: name === "recursive" ? wizardRecursive : [],
      carousel: paths(view?.model, "filePath"),
      highlight: view?.model?.get(view.currentIndex)?.filePath ?? "",
      carouselScreen: carousel.item?.screenName ?? "",
      carouselUrl: view?.model?.get(0)?.fileUrl ?? ""
    };
  }

  function checkGallerySearch() {
    panel.contentItem.filterText = "same";
    gallery.updateFiltered();
    search.matches = paths(gallery.gridView.model, "path");

    const plain = {
      path: inputs + "/main/same #%.png",
      isDirectory: false
    };
    const directory = {
      path: poolImage,
      isDirectory: true
    };
    const favorite = {
      path: poolImage,
      isDirectory: false
    };
    search.partition = gallery.sortFavoritesToTop([plain, directory, favorite]).map(item => item.path + ":" + item.isDirectory);

    panel.contentItem.filterText = "";
    gallery.updateFiltered();
  }

  function ipc(name, command) {
    client.verb = name;
    client.command = command ?? ["qs", "ipc", "--pid", String(Quickshell.processId), "call", "wallpaperCarousel", name];
    client.running = true;
  }

  function finish(error) {
    clock.stop();
    proof.grabToImage(result => {
      console.log("IMAGE_GRAB|" + JSON.stringify({
                                                   saved: result.saveToFile(Quickshell.env("IMAGE_OUTPUT") + "/pickers.png")
                                                 }));
      console.log("IMAGE_BASELINE|" + JSON.stringify({
                                                       snapshots,
                                                       replies,
                                                       applied,
                                                       highlighted,
                                                       monitor,
                                                       secondMonitor,
                                                       monitorScope,
                                                       error,
                                                       wizardBeforeFavorite,
                                                       wizardDirectoryClear,
                                                       invalidAppearance,
                                                       search,
                                                       action: action?.command ?? ""
                                                     }));
      Qt.quit();
    });
  }

  function checkInvalidAppearance() {
    const favorite = WallpaperService.favoriteEntryForPath(poolImage);
    if (!favorite) {
      finish("missing pool favorite");
      return;
    }
    Settings.data.colorSchemes.monitorForColors = monitor;
    Settings.data.colorSchemes.useWallpaperColors = !favorite.useWallpaperColors;
    const before = appearanceState();
    function onSettled(result) {
      invalidAppearance = {
        before,
        after: appearanceState(),
        favoriteUsesWallpaperColors: favorite.useWallpaperColors,
        state: result.state,
        screens: result.names
      };
      finish("");
    }
    WallpaperLibrary.apply(WallpaperLibrary.entry(poolImage, false), {
                             screenName: monitor,
                             appearance: "bogus",
                             onSettled
                           });
  }

  function appearanceState() {
    return {
      linked: Settings.data.wallpaper.linkLightAndDarkWallpapers,
      darkMode: Settings.data.colorSchemes.darkMode,
      useWallpaperColors: Settings.data.colorSchemes.useWallpaperColors,
      light: WallpaperService.getWallpaperPathForSlot(monitor, "light"),
      dark: WallpaperService.getWallpaperPathForSlot(monitor, "dark")
    };
  }

  function clearWizardDirectory(step) {
    const before = Array.from(step.filteredWallpapers);
    const targetScreen = monitor;
    function onPublication(screenName) {
      if (screenName !== targetScreen)
        return;
      WallpaperLibrary.entriesChanged.disconnect(onPublication);
      Qt.callLater(recordClear);
    }
    function recordClear() {
      wizardDirectoryClear = {
        before,
        immediate,
        refreshed: Array.from(step.filteredWallpapers),
        shared: WallpaperLibrary.paths(targetScreen).slice(),
        directory: step.selectedDirectory
      };
    }
    WallpaperLibrary.entriesChanged.connect(onPublication);
    step.selectedDirectory = "";
    const immediate = Array.from(step.filteredWallpapers);
    step.directoryChanged("");
  }

  Loader {
    id: carousel
    source: "Modules/Panels/Wallpaper/WallpaperCarousel.qml"
  }

  Process {
    id: client
    property string verb
    stdout: StdioCollector {
      id: reply
    }
    stderr: StdioCollector {
      id: diagnostic
    }
    onExited: code => root.replies[verb] = {
      code,
      text: reply.text.trim(),
      diagnostic: diagnostic.text.trim()
    }
  }

  // Pin the wizard and gallery to the seeded output, as the shell does.
  // An xdg-toplevel can be placed on a different (focused) output.
  PanelWindow {
    visible: true
    screen: root.outputScreen
    implicitWidth: 720
    implicitHeight: 740
    Rectangle {
      id: proof
      anchors.fill: parent
      color: "#202020"
    }
    SetupWizard {
      id: wizard
      screen: root.outputScreen
    }
    WallpaperPanel {
      id: panel
      screen: root.outputScreen
      onOpened: panel.contentItem.selectSource("local")
    }
  }

  function initialize() {
    ShellRegistration.markIpcReady();
    ImageCacheService.init();
    Settings.data.general.animationDisabled = true;
    Settings.data.colorSchemes.darkMode = true;
    Settings.data.wallpaper.useWallhaven = false;
    Settings.data.wallpaper.viewMode = "recursive";
    Settings.data.wallpaper.enableMultiMonitorDirectories = false;
    Settings.data.wallpaper.setWallpaperOnAllMonitors = false;
    Settings.data.wallpaper.showHiddenFiles = false;
    Settings.data.wallpaper.carousel.carouselMode = "wrap";
    WallpaperProviderRegistry.registerPool("picker-fixture", {
                                             id: "picker-fixture",
                                             label: "Fixture",
                                             source: "plugin",
                                             dir: inputs + "/pool"
                                           });
    Settings.data.wallpaper.monitorPools = [
          {
            name: monitor,
            pools: [
              {
                id: "picker-fixture",
                active: true,
                rotate: true
              }
            ]
          }
        ];
    WallpaperService.init();
    Qt.callLater(() => {
      wizard.open();
      WallpaperService.changeWallpaper(lightImage, monitor, "light", success => root.lightSeeded = success);
      if (secondMonitor)
        WallpaperService.changeWallpaper(otherImage, secondMonitor, "dark", success => root.secondSeeded = success);
    });
  }

  function selectScopeControl(view) {
    const path = inputs + "/main/nested/nested.png";
    for (let i = 0; i < view.model.count; i++) {
      if (view.model.get(i).filePath === path) {
        view.currentIndex = i;
        return true;
      }
    }
    return false;
  }

  Timer {
    id: clock
    interval: 60
    running: true
    repeat: true
    onTriggered: {
      // SmartPanel only presents one regular panel at a time. Read the
      // wizard's live grid before opening the gallery, then reopen for apply.
      const wizardPanel = root.findChild(wizard, WizardPanel);
      if (wizardPanel && wizardPanel.currentStep !== 1)
        wizardPanel.currentStep = 1;
      const step = root.findChild(wizardPanel, SetupWallpaperStep);
      const wizardGrid = root.findChild(step, Repeater);
      if (++root.ticks === 260) {
        root.finish("timeout: " + JSON.stringify({
                                                   phase: root.phase,
                                                   lightSeeded: root.lightSeeded,
                                                   panelCount: root.gallery?.gridView.model.count ?? -1,
                                                   wizardOpen: wizard.isPanelOpen,
                                                   wizardContent: !!wizardPanel,
                                                   wizardCount: wizardGrid?.count ?? -1,
                                                   initialized: root.initialized,
                                                   favoriteRequested: root.favoriteRequested,
                                                   favorites: Settings.data.wallpaper.favorites.map(row => row.path),
                                                   actionReady: ActionRegistry.ready,
                                                   ipcReady: ShellRegistration.ipcReady
                                                 }));
        return;
      }
      if (!root.initialized) {
        if (Settings.isLoaded) {
          root.initialized = true;
          root.initialize();
        }
        return;
      }
      const view = carousel.item?._currentView;
      const current = WallpaperService.getWallpaperPathForSlot(root.monitor, "dark");
      const gallery = root.gallery;
      if (root.phase === 0 && wizardGrid?.count >= 3) {
        if (!root.favoriteRequested) {
          root.wizardBeforeFavorite = Array.from(wizardGrid.model);
          root.favoriteRequested = true;
          WallpaperService.toggleFavorite(root.poolImage, "dark", root.monitor);
          return;
        }
        // Wait for the fixture's asynchronous write, not for the order under test.
        if (!Settings.data.wallpaper.favorites.some(row => row.path === root.poolImage))
          return;
        root.wizardRecursive = Array.from(wizardGrid.model);
        panel.open();
        root.phase++;
      } else if (root.phase === 1 && root.lightSeeded && (!root.secondMonitor || root.secondSeeded) && gallery?.gridView.model.count >= 3 && ActionRegistry.ready && ShellRegistration.ipcReady) {
        root.ipc("open");
        root.phase++;
      } else if (root.phase === 2 && root.replies.open) {
        if (!view) {
          root.snapshot("recursive");
          root.finish("");
          return;
        }
        if (!view.currentItem)
          return;
        root.snapshot("recursive");
        try {
          root.checkGallerySearch();
        } catch (error) {
          root.finish("gallery search: " + error);
          return;
        }
        Settings.data.wallpaper.showHiddenFiles = true;
        root.phase++;
      } else if (root.phase === 3 && view?.model?.count === 4 && gallery.gridView.model.count === 4) {
        root.snapshot("hidden");
        // Start at the pool entry rather than wherever the current wallpaper put us.
        view.currentIndex = 0;
        root.ipc("cycleNext");
        root.phase++;
      } else if (root.phase === 4 && root.replies.cycleNext) {
        root.highlighted = view.model.get(view.currentIndex).filePath;
        Settings.data.wallpaper.carousel.carouselMode = "infinite";
        root.phase++;
      } else if (root.phase === 5 && view?.model?.count > 4) {
        root.snapshot("infinite");
        if (root.snapshots.infinite.highlight !== root.highlighted) {
          root.finish("mode switch changed the highlight");
          return;
        }
        root.ipc("cyclePrevious");
        root.phase++;
      } else if (root.phase === 6 && root.replies.cyclePrevious && view.currentItem) {
        if (view.currentItem.filePath !== root.poolImage) {
          root.finish("cycle did not select the pool entry");
          return;
        }
        if (root.secondMonitor)
          root.monitorScope.before = WallpaperService.getWallpaperPathForSlot(root.secondMonitor, "dark");
        view.currentItem.pickWallpaper();
        root.phase++;
      } else if (root.phase === 7 && current === root.poolImage && view.model.count === 0) {
        root.applied.carousel = current;
        if (root.secondMonitor) {
          root.monitorScope.single = WallpaperService.getWallpaperPathForSlot(root.secondMonitor, "dark");
          Settings.data.wallpaper.enableMultiMonitorDirectories = true;
          Settings.data.wallpaper.setWallpaperOnAllMonitors = true;
          carousel.item.open();
          root.phase = 15;
          return;
        }
        gallery.selectItem(root.inputs + "/main/same #%.png", false);
        root.phase++;
      } else if (root.phase === 8 && current === root.inputs + "/main/same #%.png") {
        root.applied.panel = current;
        wizard.open();
        root.phase++;
      } else if (root.phase === 9 && wizardGrid?.count === 4) {
        const list = Array.from(wizardGrid.model);
        root.snapshots.hidden.wizard = list;
        root.snapshots.infinite.wizard = list;
        step.selectWallpaper(root.inputs + "/main/nested/nested.png");
        root.phase++;
      } else if (root.phase === 10 && current === root.inputs + "/main/nested/nested.png") {
        root.applied.wizard = current;
        root.applied.light = WallpaperService.getWallpaperPathForSlot(root.monitor, "light");
        root.clearWizardDirectory(step);
        root.phase++;
      } else if (root.phase === 11 && root.wizardDirectoryClear.shared) {
        if (!root.action) {
          root.finish("missing action");
          return;
        }
        root.ipc("action", [Quickshell.shellDir + "/Scripts/bash/" + root.action.command.split(" ")[0], ...root.action.command.split(" ").slice(1)]);
        root.phase++;
      } else if (root.phase === 12 && root.replies.action) {
        root.ipc("close");
        root.phase++;
      } else if (root.phase === 13 && root.replies.close) {
        root.ipc("toggle");
        root.phase++;
      } else if (root.phase === 14 && root.replies.toggle) {
        root.phase = 18;
        root.checkInvalidAppearance();
      } else if (root.phase === 15 && view && root.selectScopeControl(view)) {
        root.phase++;
      } else if (root.phase === 16 && view?.currentItem?.filePath === root.inputs + "/main/nested/nested.png") {
        view.currentItem.pickWallpaper();
        root.phase++;
      } else if (root.phase === 17 && current === root.inputs + "/main/nested/nested.png" && view.model.count === 0) {
        root.monitorScope.all = WallpaperService.getWallpaperPathForSlot(root.secondMonitor, "dark");
        Settings.data.wallpaper.enableMultiMonitorDirectories = false;
        Settings.data.wallpaper.setWallpaperOnAllMonitors = false;
        gallery.selectItem(root.inputs + "/main/same #%.png", false);
        root.phase = 8;
      }
    }
  }
}
