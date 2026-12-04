import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Wallpaper
import qs.Services.UI

ShellRoot {
  id: root

  readonly property var modelData: Quickshell.screens[0]
  readonly property string inputs: Quickshell.env("IMAGE_FIXTURES")
  readonly property string main: inputs + "/main"
  readonly property string inner: main + "/inner"
  readonly property string nested: inner + "/nested"
  readonly property string custom: main + "/custom"
  readonly property string customNested: custom + "/trip"
  readonly property bool galleryReady: panel.contentItem?.screenRepeater.itemAt(1) != null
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

  function report(error, result) {
    console.log("IMAGE_GRAB|" + JSON.stringify({
                                                 saved: result.saveToFile(Quickshell.env("IMAGE_OUTPUT") + "/browse-proof.png")
                                               }));
    console.log("IMAGE_BASELINE|" + JSON.stringify({
                                                     error,
                                                     snapshots,
                                                     publications,
                                                     target: modelData?.name ?? ""
                                                   }));
    Qt.quit();
  }

  function record(name) {
    const rows = [];
    for (let i = 0; i < 2; i++) {
      const view = panel.contentItem.screenRepeater.itemAt(i);
      const model = view.gridView.model;
      const images = [];
      const directories = [];
      for (let j = 0; j < model.count; j++) {
        const row = model.get(j);
        (row.isDirectory ? directories : images).push(row.path);
      }
      rows.push({
                  path: view.currentBrowsePath,
                  images,
                  directories
                });
    }
    snapshots[name] = rows;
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
      Qt.callLater(done); // let both panel delegates consume entriesChanged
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
                                                                                    pending: Array.from(root.pending)
                                                                                  }))
  }
}
