import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.Wallpaper
import qs.Scripts.dev.fixtures as LifecycleFixtures
import qs.Services.Plugins
import qs.Services.UI

// Each output browses the shared wallpaper list on its own; the panel shows the
// configured folder of the output selected in it, through Local Disk.
ShellRoot {
  id: root

  readonly property var modelData: Quickshell.screens[0]
  readonly property string inputs: Quickshell.env("IMAGE_FIXTURES")
  readonly property string main: inputs + "/main"
  readonly property string inner: main + "/inner"
  readonly property string nested: inner + "/nested"
  readonly property string custom: main + "/custom"
  readonly property string customNested: custom + "/trip"
  readonly property string localDisk: Quickshell.shellDir + "/builtin/plugins/local-disk"
  readonly property bool galleryReady: panel.isPanelVisible && listing(panel.contentItem) !== null
  property var panelSteps: []
  property var panelRows: []
  property var afterPanel: null
  property var pending: new Set()
  property var afterPublication: null
  property var snapshots: ({})
  property var publications: ({})
  property string isolatedStage: ""

  FloatingWindow {
    visible: true
    screen: root.modelData
    implicitWidth: 720
    implicitHeight: 740
    Rectangle {
      id: proof
      anchors.fill: parent
      color: "#202020"
    }
    WallpaperPanel {
      id: panel
      screen: root.modelData
    }
  }

  function finish(error) {
    proof.grabToImage(result => report(error, result));
  }

  Timer {
    id: leave
    interval: 0
    onTriggered: Qt.quit()
  }

  function report(error, result) {
    console.log("IMAGE_GRAB|" + JSON.stringify({
                                                 saved: result.saveToFile(Quickshell.env("IMAGE_OUTPUT") + "/browse-proof.png")
                                               }));
    console.log("IMAGE_BASELINE|" + JSON.stringify({
                                                     error,
                                                     snapshots,
                                                     publications,
                                                     panel: panelRows,
                                                     target: modelData?.name ?? ""
                                                   }));
    // Take the panel down first, as a user would leave it.
    panel.closeImmediately();
    leave.start();
  }

  function record(name) {
    const rows = [];
    for (let i = 0; i < 2; i++) {
      const output = Quickshell.screens[i].name;
      rows.push({
                  path: WallpaperLibrary.getCurrentBrowsePath(output),
                  images: WallpaperLibrary.paths(output).slice(),
                  directories: (WallpaperLibrary._lists[output]?.directories ?? []).slice()
                });
    }
    snapshots[name] = rows;
  }

  // The folder listing mounted in the panel, or null.
  function listing(item) {
    if (item?.focusViewportByDefault && item.request?.browser)
      return item;
    for (const child of item?.children ?? []) {
      const found = listing(child);
      if (found)
        return found;
    }
    return null;
  }

  // Walk the panel through [output index, folder to enter, folder it must show].
  // A folder that never shows up ends in the timeout below.
  function showInPanel(steps, done) {
    panelRows = [];
    panelSteps = steps;
    afterPanel = done;
    startPanelStep();
  }

  function startPanelStep() {
    const [output, folder] = panelSteps[0];
    if (folder)
      listing(panel.contentItem).request.browser.navigate(folder);
    else
      panel.contentItem.selectedScreenName = Quickshell.screens[output].name;
  }

  function checkPanelStep() {
    const browser = listing(panel.contentItem)?.request.browser;
    const [output, , expected] = panelSteps[0];
    if (browser?.status !== "ready" || browser.currentPath !== expected)
      return;
    const images = [];
    const directories = [];
    for (let i = 0; i < browser.count; i++) {
      const row = browser.entry(i);
      (row.directory ? directories : images).push(row.path);
    }
    panelRows.push({
                     output,
                     path: browser.currentPath,
                     images,
                     directories
                   });
    panelSteps = panelSteps.slice(1);
    if (panelSteps.length > 0) {
      startPanelStep();
      return;
    }
    const done = afterPanel;
    afterPanel = null;
    done();
  }

  Timer {
    running: root.panelSteps.length > 0
    interval: 30
    repeat: true
    onTriggered: root.checkPanelStep()
  }

  // Put the bundled Local Disk source into the running plugin set.
  function publishLocalDisk() {
    localDiskManifest.waitForJob();
    const manifest = JSON.parse(localDiskManifest.text());
    const key = Settings.store.localDiskSource;
    const component = Qt.createComponent("file://" + localDisk + "/" + manifest.entryPoints.wallpapers);
    if (component.status !== Component.Ready) {
      finish(component.errorString());
      return false;
    }
    Registry.installedPlugins = {
      [key]: manifest
    };
    Registry.pluginStates = {
      [key]: {
        enabled: true,
        sourceUrl: Registry.builtinSourceUrl
      }
    };
    LifecycleFixtures.PluginLifecycleFixture.publish(key, {
                                                       manifest,
                                                       api: Service.createPluginAPI(key, manifest, null, {}, {}, {}, I18n.langCode, localDisk),
                                                       wallpaperSelection: {
                                                         component,
                                                         revisionId: localDisk
                                                       }
                                                     });
    return true;
  }

  FileView {
    id: localDiskManifest
    path: root.localDisk + "/manifest.json"
    blockLoading: true
  }

  function scan(action, done) {
    pending = new Set(Quickshell.screens.map(screen => screen.name));
    afterPublication = done;
    action();
  }

  function onPublication(screenName) {
    if (isolatedStage)
      publications[isolatedStage].push(screenName);
    if (pending.delete(screenName) && pending.size === 0) {
      const done = afterPublication;
      afterPublication = null;
      Qt.callLater(done); // let every listener consume entriesChanged
    }
  }

  function browseBoth(first, second) {
    WallpaperLibrary.setBrowsePath(Quickshell.screens[0].name, first);
    WallpaperLibrary.setBrowsePath(Quickshell.screens[1].name, second);
  }

  function checkSingleDirectoryEdit() {
    record("before-single-edit");
    scan(() => Settings.data.wallpaper.directory = inner, afterSingleDirectoryEdit);
  }

  function afterSingleDirectoryEdit() {
    record("single-edit");
    scan(() => Settings.data.wallpaper.directory = main, startMultiModeCheck);
  }

  function startMultiModeCheck() {
    scan(() => browseBoth(nested, customNested), checkEnableMulti);
  }

  function checkEnableMulti() {
    record("before-enable-multi");
    scan(() => Settings.data.wallpaper.enableMultiMonitorDirectories = true, afterEnableMulti);
  }

  function afterEnableMulti() {
    record("enable-multi");
    scan(() => browseBoth(nested, customNested), checkMultiDirectoryEdit);
  }

  function checkMultiDirectoryEdit() {
    record("before-multi-edit");
    scan(() => Settings.data.wallpaper.directory = inner, afterMultiDirectoryEdit);
  }

  function afterMultiDirectoryEdit() {
    record("multi-edit");
    // One browser serves both outputs: a folder entered on the first output is
    // left when the second is selected, and never becomes a configured folder.
    showInPanel([[0, "", inner], [0, nested, nested], [1, "", custom], [1, customNested, customNested], [0, "", inner]], afterPanelOutputs);
  }

  function afterPanelOutputs() {
    record("after-panel");
    scan(() => Settings.data.wallpaper.directory = main, startDisableMultiCheck);
  }

  function startDisableMultiCheck() {
    scan(() => browseBoth(nested, customNested), checkDisableMulti);
  }

  function checkDisableMulti() {
    record("before-disable-multi");
    scan(() => Settings.data.wallpaper.enableMultiMonitorDirectories = false, afterDisableMulti);
  }

  function afterDisableMulti() {
    record("disable-multi");
    scan(() => Settings.data.wallpaper.enableMultiMonitorDirectories = true, checkFlatScan);
  }

  function scanOne(stage, action, done) {
    isolatedStage = stage;
    publications[stage] = [];
    pending = new Set([modelData.name]);
    afterPublication = done;
    action();
  }

  function recordIsolatedScan() {
    record(isolatedStage);
    isolatedStage = "";
  }

  function checkFlatScan() {
    record("before-flat");
    scanOne("flat", () => WallpaperLibrary.setBrowsePath(modelData.name, inner), afterFlatScan);
  }

  function afterFlatScan() {
    recordIsolatedScan();
    scan(() => Settings.data.wallpaper.viewMode = "recursive", checkRecursiveScan);
  }

  function checkRecursiveScan() {
    record("before-recursive");
    scanOne("recursive", () => WallpaperService.setMonitorDirectory(modelData.name, inner), afterRecursiveScan);
  }

  function afterRecursiveScan() {
    recordIsolatedScan();
    scanOne("empty", () => WallpaperService.setMonitorDirectory(modelData.name, inputs + "/empty"), afterEmptyScan);
  }

  function afterEmptyScan() {
    recordIsolatedScan();
    finish("");
  }

  function openGallery() {
    if (Quickshell.screens.length !== 2) {
      finish("expected two outputs");
      return;
    }
    Settings.data.general.animationDisabled = true;
    Settings.data.wallpaper.monitorDirectories = [
          {
            name: Quickshell.screens[1].name,
            directory: custom
          }
        ];
    if (!publishLocalDisk())
      return;
    WallpaperService.init();
    Qt.callLater(panel.open);
  }

  Timer {
    // Settings can already be loaded when this fixture is constructed.
    running: Settings.isLoaded
    interval: 0
    onTriggered: root.openGallery()
  }

  onGalleryReadyChanged: {
    if (galleryReady)
      Qt.callLater(startSingleDirectoryCheck);
  }

  function startSingleDirectoryCheck() {
    scan(() => browseBoth(nested, nested), checkSingleDirectoryEdit);
  }

  Connections {
    target: WallpaperLibrary
    function onEntriesChanged(screenName, count) {
      root.onPublication(screenName);
    }
  }

  Timer {
    running: true
    interval: 16000
    onTriggered: root.finish("waiting for browse publications: " + JSON.stringify({
                                                                                    open: panel.isPanelOpen,
                                                                                    ready: root.galleryReady,
                                                                                    pending: Array.from(root.pending),
                                                                                    panel: root.panelSteps,
                                                                                    shown: root.listing(panel.contentItem)?.request.browser.currentPath ?? ""
                                                                                  }))
  }
}
