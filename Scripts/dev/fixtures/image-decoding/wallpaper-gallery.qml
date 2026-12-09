import QtQuick
import Quickshell
import Quickshell.Io
import "wallpaper-gallery-readiness.js" as Readiness
import qs.Commons
import qs.Modules.Panels.Wallpaper
import qs.Services.UI
import qs.Widgets

ShellRoot {
  id: root
  readonly property string inputs: Quickshell.env("IMAGE_FIXTURES")
  readonly property string output: Quickshell.env("IMAGE_OUTPUT")
  readonly property var modelData: Quickshell.screens[0]
  readonly property var localPaths: [inputs + "/gallery/0-Motion.webp", inputs + "/gallery/1-Corrupt.webp", inputs + "/gallery/2-Still.heic"]
  readonly property string remoteBase: Quickshell.env("IMAGE_GALLERY_URL")
  readonly property var remotePaths: [remoteBase + "/motion.jpg", remoteBase + "/bad.jpg", remoteBase + "/heic.jpg"]
  property string phase: "local"
  property bool localPublished: false
  property bool closed: false
  readonly property var grid: currentGrid(panel.contentItem, phase)
  property int pending: 0
  property var snapshots: []
  property var afterCapture: null
  property var previews: []
  Component {
    id: previewTrack
    QtObject {
      required property string cohort
      required property int index
      required property Item tile
      required property NImageRounded item
      property int captures: 0
      property int lastFrame: -1
      readonly property var warning: item ? root.find(item, root.isWarning) : null
      readonly property bool warningReady: warning?.maskImage?.status === Image.Ready
      onWarningReadyChanged: root.wake()
      readonly property int status: item?.status ?? Image.Null
      readonly property string imageState: item?.imageState ?? "idle"
      onStatusChanged: root.wake()
      onImageStateChanged: root.wake()
    }
  }
  FileView {
    path: Quickshell.env("IMAGE_ICON_DIR") + "/icons.json"
    onLoaded: IconRegistry.register("fixture:atmosphera-icons", JSON.parse(text()), Quickshell.env("IMAGE_ICON_DIR"))
  }
  function find(item, accept) {
    if (accept(item))
      return item;
    for (var i = 0; item.children && i < item.children.length; ++i) {
      var found = find(item.children[i], accept);
      if (found)
        return found;
    }
    return null;
  }
  function isWarning(item) {
    return !!Icon.warning && "maskImage" in item && item.icon === Icon.warning;
  }
  function grab(item, name) {
    ++pending;
    if (!item.grabToImage(result => root.captureFinished(name, result))) {
      console.error("Capture rejected: " + name);
      Qt.exit(4);
    }
  }
  function captureFinished(name, result) {
    console.log("IMAGE_GRAB|" + JSON.stringify({
                                                 name: name,
                                                 saved: result.saveToFile(root.output + "/" + name + ".png")
                                               }));
    --pending;
    if (!pending && afterCapture) {
      const next = afterCapture;
      afterCapture = null;
      Qt.callLater(next);
    } else {
      wake();
    }
  }
  function sample(track, frame) {
    const image = track.item;
    const name = track.cohort + "-image-" + track.index + "-" + track.captures;
    ++track.captures;
    track.lastFrame = frame;
    snapshots.push({
                     cohort: track.cohort,
                     index: track.index,
                     referenceFrame: frame,
                     source: image.imagePath,
                     status: image.status,
                     animationIntent: image.animationIntent,
                     reason: image.errorReason
                   });
    grab(image, name);
    if (track.index === 1)
      grab(track.tile, track.cohort + "-failure-tile");
  }
  function currentGrid(content, cohort) {
    if (cohort === "local")
      return content?.screenRepeater.itemAt(0)?.gridView ?? null;
    if (cohort === "remote")
      return content?.wallhavenView.gridView ?? null;
    return null;
  }
  function observePublication(screenName) {
    if (screenName !== modelData.name)
      return;
    localPublished = Readiness.matchesRows(WallpaperLibrary.entries(screenName, "", false), localPaths);
    wake();
  }
  function trackPreview(cohort, index, path) {
    const existing = previews.find(track => track.cohort === cohort && track.index === index);
    if (existing)
      return existing;
    const tile = grid.itemAtIndex(index);
    const image = tile && find(tile, item => "imagePath" in item);
    if (!image || image.imagePath !== path)
      return null;
    const track = previewTrack.createObject(root, {
                                              cohort: cohort,
                                              index: index,
                                              tile: tile,
                                              item: image
                                            });
    previews.push(track);
    return track;
  }
  function wake() {
    Qt.callLater(advance);
  }
  function advance() {
    if (pending)
      return;
    if (phase === "retiring") {
      if (closed && previewsRetired())
        finish();
      return;
    }
    if (!grid || !panel.isPanelOpen || (phase === "local" && !localPublished))
      return;
    const paths = phase === "local" ? localPaths : remotePaths;
    const frame = reference.status === AnimatedImage.Ready ? reference.currentFrame : -1;
    let complete = true;
    // Each row can become terminal independently. The corrupt HTTP response
    // deliberately waits for the first captured motion frame.
    for (let index = 0; index < paths.length; ++index) {
      const track = trackPreview(phase, index, paths[index]);
      const motion = index === 0;
      if (track && Readiness.captureReady(track.item, paths[index], motion, frame, track.lastFrame, track.captures, track.warningReady))
        sample(track, frame);
      if (!track || track.captures !== (motion ? 11 : 1))
        complete = false;
    }
    if (complete && !pending)
      capturePanel();
  }
  function capturePanel() {
    const cohort = phase;
    phase = "panel-capture";
    afterCapture = cohort === "local" ? showRemote : retire;
    grab(panel, cohort + "-panel");
  }
  function showRemote() {
    phase = "remote";
    Settings.data.general.animationDisabled = false;
    Settings.data.wallpaper.useWallhaven = true;
    WallhavenService.searchCompleted([
                                       {
                                         id: "motion",
                                         thumbs: {
                                           large: remotePaths[0]
                                         }
                                       },
                                       {
                                         id: "bad",
                                         thumbs: {
                                           large: remotePaths[1]
                                         }
                                       },
                                       {
                                         id: "heic",
                                         thumbs: {
                                           large: remotePaths[2]
                                         }
                                       }
                                     ], {});
    wake();
  }
  function retire() {
    phase = "retiring";
    panel.close();
  }
  function observeClosed() {
    closed = true;
    wake();
  }
  function previewsRetired() {
    return previews.every(track => !track.item || track.item.imageState === "idle");
  }
  function finish() {
    console.log("IMAGE_BASELINE|" + JSON.stringify({
                                                     snapshots: snapshots,
                                                     retired: previewsRetired(),
                                                     warningColor: [Math.round(AtmoColor.mError.r * 255), Math.round(AtmoColor.mError.g * 255), Math.round(AtmoColor.mError.b * 255), 255]
                                                   }));
    Qt.quit();
  }
  FloatingWindow {
    id: window
    visible: true
    implicitWidth: 1000
    implicitHeight: 800
    color: "#202020"
    // A playing reference supplies distinct source frame events. The two
    // static preview grids must still present frame zero on every grab.
    AnimatedImage {
      id: reference
      source: "file://" + root.inputs + "/Motion.gif"
      visible: false
      onStatusChanged: root.wake()
      onCurrentFrameChanged: root.wake()
    }
    WallpaperPanel {
      id: panel
      screen: root.modelData
      onOpened: {
        panel.contentItem.selectSource("local");
        root.wake();
      }
      onClosed: root.observeClosed()
      onContentItemChanged: root.wake()
    }
  }
  Component.onCompleted: {
    ImageCacheService.init();
    Settings.data.general.animationDisabled = true;
    Settings.data.wallpaper.useWallhaven = false;
    Settings.data.wallpaper.viewMode = "single";
    Settings.data.wallpaper.sortOrder = "name";
    Settings.data.wallpaper.directory = root.inputs + "/gallery";
    WallpaperLibrary.refreshScreen(root.modelData.name);
    observePublication(modelData.name);
    Qt.callLater(() => panel.open());
  }
  onGridChanged: wake()
  Connections {
    target: WallpaperLibrary
    function onEntriesChanged(screenName, count) {
      root.observePublication(screenName);
    }
  }
  Connections {
    target: root.grid
    function onCountChanged() {
      root.wake();
    }
  }
  Connections {
    target: root.grid?.contentItem ?? null
    function onChildrenChanged() {
      root.wake();
    }
  }
  Timer {
    interval: 20000
    running: true
    onTriggered: Qt.exit(3)
  }
}
