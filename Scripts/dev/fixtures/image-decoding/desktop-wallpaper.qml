import QtQuick
import Quickshell
import "desktop-wallpaper-events.js" as Events
import qs.Commons
import qs.Modules.Background as Desktop
import qs.Services.Compositor
import qs.Services.UI

ShellRoot {
  id: root
  readonly property string inputs: Quickshell.env("IMAGE_FIXTURES")
  readonly property string output: Quickshell.env("IMAGE_OUTPUT")
  readonly property string monitor: Quickshell.screens[0].name
  readonly property bool plainFade: Quickshell.env("IMAGE_DESKTOP_PLAIN_FADE") === "1"
  readonly property bool nativeParallax: Quickshell.env("IMAGE_DESKTOP_NATIVE_PARALLAX") === "1"
  readonly property bool startupSkipProbe: Quickshell.env("IMAGE_DESKTOP_STARTUP_SKIP") === "1"
  readonly property var transitions: plainFade ? ["none", "fade"] : ["none", "fade", "wipe", "disc", "stripes", "pixelate", "honeycomb"]
  readonly property int duration: plainFade ? 850 : 200
  readonly property var desktopView: background.item?.instances[0]?.item ?? null
  property var animationStarts: []
  property bool fadeSampled: false
  property bool startupSampled: false
  property int fadeCompletionCount: -1
  property string startupPresentation: ""
  readonly property string startupPath: inputs + "/frame-1.png"
  property var startupAck: null
  property int pending: 0
  property int phase: 0
  property int transitionIndex: 0
  property int completionFloor: 0
  property string expectedPath: ""
  readonly property bool redControl: Quickshell.env("IMAGE_DESKTOP_RED") === "1"
  readonly property bool softwareProbe: Quickshell.env("IMAGE_DESKTOP_SOFTWARE_PROBE") === "1"
  // A plugin background root with the same per-screen contract (for example
  // parallax-wallpaper) replaces the shell's own background.
  readonly property string pluginRoot: Quickshell.env("IMAGE_DESKTOP_ROOT")
  property var snapshots: []
  property var completions: []
  property var reopenedOverviews: []
  property var afterCapture: null
  property var afterReopen: null
  QtObject {
    id: niriFixture
    readonly property bool ready: true
    readonly property bool overviewActive: false
    readonly property string focusedWorkspaceId: "1"
    readonly property string focusedWindowId: "2"
    readonly property var workspaces: ({
                                         count: 1,
                                         get: () => ({
                                           id: "1",
                                           output: root.monitor,
                                           isActive: true,
                                           isFocused: true,
                                           activeWindowId: "2"
                                         })
  })
  readonly property var windows: [
    {
      id: "1",
      workspaceId: "1",
      isFloating: false,
      layout: {
        posInScrollingLayout: [1, 1]
      }
    },
    {
      id: "2",
      workspaceId: "1",
      isFloating: false,
      layout: {
        posInScrollingLayout: [2, 1]
      }
    }
  ]
  readonly property var outputSnapshot: ({
                                           available: false,
                                           outputs: {}
                                         })
  signal statePublished
  signal displayScalesChanged
}
function desktop() {
  return desktopView;
}
function overview() {
  return overviewLoader.item?.item?.instances[0] ?? null;
}
function visual(window) {
  // Sample the drawable root. On older shells the source buffers are
  // siblings below the legacy shader; the plain drawer composes both layers.
  for (var i = window.contentItem.children.length - 1; i >= 0; --i) {
    var child = window.contentItem.children[i];
    if (child.visible && child.width > 0 && child.height > 0)
      return child;
  }
  return null;
}
function grab(item, name) {
  if (item && item.grabToImage(result => {
    console.log("IMAGE_GRAB|" + JSON.stringify({
                                                 name: name,
                                                 saved: result.saveToFile(root.output + "/" + name + ".png")
                                               }));
    --root.pending;
  })) {
    ++pending;
    return;
  }
  console.error("Wallpaper grab rejected: " + name);
  Qt.exit(3);
}
function beginRequest(path) {
  expectedPath = path;
  completionFloor = completions.length;
}
function request(path) {
  beginRequest(path);
  WallpaperService.wallpaperChanged(monitor, path);
}
function acknowledgment() {
  return Events.acknowledgment(completions, completionFloor, expectedPath);
}
function overviewMatches(ack) {
  const view = overview();
  const image = view ? visual(view) : null;
  return image && Events.overviewReady(ack, view.wallpaper, view.preprocessedWallpaper, String(image.source ?? ""), image.status === Image.Ready);
}
function presented() {
  const view = desktop();
  return view && view.visible && view.wallpaperReady && !view.transitioning && visual(view);
}
function settled() {
  const ack = acknowledgment();
  return ack && presented() && overviewMatches(ack);
}
function failed() {
  const view = desktop();
  return view && Events.failed(view.errorReason, view.transitioning, acknowledgment());
}
function finishAfterTeardown() {
  phase = 7;
  background.active = false;
  overviewLoader.active = false;
}
// A new overview surface, while the desktop stays as it is.
function reopenOverview(next) {
  const name = snapshots[snapshots.length - 1].name;
  const announced = completions.length;
  overviewLoader.active = false;
  overviewLoader.active = true;
  root.phase = 9;
  root.afterReopen = function () {
    reopenedOverviews.push({
                             name: name,
                             path: overview().wallpaper,
                             announcements: completions.length - announced
                           });
    grab(visual(overview()), name + "-reopened-overview");
    root.afterCapture = next;
  };
}
function requestTransition() {
  Settings.data.wallpaper.transitionType = [transitions[transitionIndex]];
  request(inputs + "/frame-" + (transitionIndex % 2 + 1) + ".png");
}
function snapshot(name) {
  var view = desktop();
  const drawable = visual(view);
  const center = nativeParallax ? drawable.mapToItem(view.contentItem, drawable.width / 2, drawable.height / 2) : null;
  snapshots.push({
                   name: name,
                   transitioning: view.transitioning,
                   parallax: nativeParallax ? {
                                                active: view.parallaxActive,
                                                offset: view.parallaxOffset,
                                                drawnOffset: center.x - view.contentItem.width / 2,
                                                verticalOffset: center.y - view.contentItem.height / 2
                                              } : null,
                   ready: view.wallpaperReady,
                   reason: view.errorReason || "",
                   current: view.currentWallpaper ? view.currentWallpaper.source : "",
                   result: view.currentWallpaper ? view.currentWallpaper.imageResult : {},
                   overview: {
                     path: overview().wallpaper,
                     cached: overview().preprocessedWallpaper,
                     image: visual(overview()) ? {
                                                   source: visual(overview()).source || "",
                                                   state: visual(overview()).imageState || "",
                                                   status: visual(overview()).status || 0,
                                                   width: visual(overview()).width,
                                                   height: visual(overview()).height
                                                 } : null
                   }
                 });
  grab(visual(view), name + "-desktop");
  grab(visual(overview()), name + "-overview");
}
function finish() {
  const expected = [inputs + "/Motion.webp", inputs + "/Motion.webp"];
  for (let i = 0; i < transitions.length; ++i)
    expected.push(inputs + "/frame-" + (i % 2 + 1) + ".png");
  expected.push(WallpaperService.createSolidColorPath("#123456"));
  console.log("IMAGE_BASELINE|" + JSON.stringify({
                                                   snapshots: root.snapshots,
                                                   completions: root.completions,
                                                   reopenedOverviews: root.reopenedOverviews,
                                                   starts: root.animationStarts,
                                                   startupPresentation: root.startupPresentation,
                                                   fadeCompletionCount: root.fadeCompletionCount,
                                                   completionsInOrder: Events.inOrder(root.completions, expected),
                                                   destroyed: !root.desktop() && !root.overview(),
                                                   effective: {
                                                     overviewBlur: Settings.data.wallpaper.overviewBlur,
                                                     overviewTint: Settings.data.wallpaper.overviewTint,
                                                     transitionDuration: Settings.data.wallpaper.transitionDuration
                                                   }
                                                 }));
  Qt.quit();
}
Component {
  id: shellBackground
  Desktop.Background {}
}
Loader {
  id: background
  Component.onCompleted: {
    if (root.pluginRoot)
    setSource("file://" + root.pluginRoot, {
                pluginApi: {
                  pluginSettings: {},
                  manifest: {
                    metadata: {
                      defaultSettings: {}
                    }
                  }
                }
              });
    else
    sourceComponent = shellBackground;
  }
}
Loader {
  id: overviewLoader
  sourceComponent: Desktop.Overview {
    active: true
  }
}
Connections {
  target: root.plainFade ? root.desktopView : null
  function onTransitioningChanged() {
    const view = root.desktopView;
    if (view.transitioning) {
      root.animationStarts.push({
                                  phase: root.phase,
                                  choice: Settings.data.wallpaper.transitionType[0],
                                  progress: view.transitionProgress,
                                  startup: view.isStartupTransition
                                });
    }
  }
  function onTransitionProgressChanged() {
    const view = root.desktopView;
    if (!view.transitioning || view.transitionProgress < 0.35 || view.transitionProgress > 0.65)
      return;
    if (root.phase === 0 && !root.startupSampled) {
      root.startupSampled = true;
      root.grab(root.visual(view), "startup-mid-desktop");
    } else if (root.phase === 4 && root.transitionIndex === 1 && !root.fadeSampled) {
      root.fadeSampled = true;
      root.fadeCompletionCount = root.completions.length - root.completionFloor;
      root.grab(root.visual(view), "fade-mid-desktop");
      root.grab(root.visual(root.overview()), "fade-mid-overview");
    }
  }
}
Connections {
  target: WallpaperService
  function onWallpaperProcessingComplete(screenName, path, cachedPath) {
    if (screenName !== root.monitor)
      return;
    if (root.phase === 0) {
      if (!root.startupAck && path === root.startupPath) {
        root.startupAck = {
          path: path,
          cached: cachedPath
        };
        root.startupPresentation = path;
        if (root.plainFade)
          root.grab(root.visual(root.desktop()), "startup-end-desktop");
      }
      return;
    }
    const view = root.desktop();
    var index = root.completions.length;
    root.completions.push({
                            path: path,
                            cached: cachedPath,
                            transitioning: view?.transitioning ?? false,
                            visible: view?.visible ?? false
                          });
    // Verify the acknowledged wallpaper's pixels separately. A grab is
    // asynchronous and does not identify the buffer that triggered the signal.
    if (!root.redControl && view?.visible)
      root.grab(root.visual(view), "ack-" + index);
  }
}
Component.onCompleted: {
  ImageCacheService.init();
  WallpaperService.init();
  Settings.data.wallpaper.transitionType = ["fade"];
  Settings.data.wallpaper.transitionDuration = root.duration;
  Settings.data.wallpaper.skipStartupTransition = !root.plainFade || root.startupSkipProbe;
  Settings.data.wallpaper.overviewBlur = 0;
  Settings.data.wallpaper.overviewTint = 0;
  if (root.nativeParallax) {
    // Feed the normal snapshot publisher after compositor detection. The
    // right tile is focused, independently of other session windows.
    Qt.callLater(() => {
      CompositorService.isNiri = true;
      CompositorService.backend = niriFixture;
      CompositorService.setupBackendConnections();
    });
    const parallax = Settings.data.wallpaper.parallax;
    parallax.enabled = true;
    parallax.amount = 40;
    parallax.duration = 100;
    parallax.zoom = 1;
    parallax.autoZoom = false;
    parallax.invert = false;
  }
}
function advance() {
  if (!WallpaperService.isInitialized)
    return;
  if (root.pending)
    return;
  if (root.afterCapture) {
    var next = root.afterCapture;
    root.afterCapture = null;
    next();
    return;
  }
  if (root.redControl && root.phase === 1 && root.settled()) {
    root.snapshot("red-control");
    root.afterCapture = root.finish;
    return;
  }
  if (root.startupSkipProbe && root.startupPresentation) {
    root.finish();
    return;
  }
  if (root.phase === 0 && root.startupAck && root.presented() && (root.softwareProbe || root.overviewMatches(root.startupAck))) {
    root.phase = 1;
    root.request(root.inputs + "/Motion.webp");
  } else if (root.phase === 1 && root.softwareProbe && root.acknowledgment() && root.presented()) {
    root.phase = 8;
    root.snapshot("software");
    root.afterCapture = root.finish;
  } else if (root.phase === 1 && !root.softwareProbe && root.settled()) {
    root.snapshot("valid");
    root.afterCapture = function () {
      root.phase = 2;
      root.request(root.inputs + "/Corrupt.webp");
    };
  } else if (root.phase === 2 && root.failed()) {
    root.snapshot("invalid");
    root.afterCapture = function () {
      root.phase = 3;
      root.request(root.inputs + "/frame-1.png");
      root.request(root.inputs + "/frame-2.png");
      root.request(root.inputs + "/Motion.webp");
    };
  } else if (root.phase === 3 && root.settled()) {
    root.snapshot("newest");
    root.afterCapture = () => root.reopenOverview(() => {
      root.phase = 4;
      root.requestTransition();
    });
  } else if (root.phase === 9 && root.overview() && root.overviewMatches(root.acknowledgment())) {
    const next = root.afterReopen;
    root.phase = 10;
    next();
  } else if (root.phase === 4 && root.settled()) {
    root.snapshot(root.transitions[root.transitionIndex]);
    root.afterCapture = function () {
      ++root.transitionIndex;
      if (root.transitionIndex < root.transitions.length) {
        root.requestTransition();
      } else {
        root.phase = 5;
        const color = "#123456";
        const path = WallpaperService.createSolidColorPath(color);
        if (root.nativeParallax) {
          root.beginRequest(path);
          WallpaperService.setSolidColor(color);
        } else {
          root.request(path);
        }
      }
    };
  } else if (root.phase === 5 && root.settled()) {
    root.snapshot("solid");
    root.afterCapture = () => root.reopenOverview(() => {
      root.phase = 6;
      root.request(root.inputs + "/Missing.webp");
    });
  } else if (root.phase === 6 && root.failed()) {
    root.snapshot("solid-invalid");
    root.afterCapture = root.finishAfterTeardown;
  } else if (root.phase === 7 && !background.item && !overviewLoader.item) {
    root.finish();
  }
}
Timer {
  // Poll observable state, not elapsed time. The watchdog below bounds the wait.
  interval: 100
  running: true
  repeat: true
  onTriggered: root.advance()
}
Timer {
  interval: 23000
  running: true
  onTriggered: {
    const view = root.desktop();
    console.log("IMAGE_TIMEOUT|" + JSON.stringify({
                                                    phase: root.phase,
                                                    snapshots: root.snapshots.map(row => row.name),
                                                    completions: root.completions.length,
                                                    view: !!view,
                                                    expected: root.expectedPath,
                                                    front: view?.currentWallpaper?.imageState,
                                                    back: view?.nextWallpaper?.imageState,
                                                    error: view?.errorReason,
                                                    overview: !!root.overview()
                                                  }));
    Qt.exit(3);
  }
}
}
