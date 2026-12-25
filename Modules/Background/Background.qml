import QtQuick
import Quickshell
import Quickshell.Wayland
import "../../Helpers/WallpaperDrawer.js" as WallpaperDrawer
import "../../Helpers/WallpaperWorkspace.js" as WallpaperWorkspace
import qs.Commons
import qs.Services.Compositor
import qs.Services.Power
import qs.Services.UI

Variants {
  id: backgroundVariants
  model: Quickshell.screens

  delegate: Loader {

    required property ShellScreen modelData

    active: modelData && Settings.data.wallpaper.enabled && (!PowerProfileService.atmospheraPerformanceMode || !Settings.data.atmospheraPerformance.disableWallpaper)

    sourceComponent: PanelWindow {
      id: root

      // Internal state management
      property real transitionProgress: 0
      property bool isStartupTransition: true
      property bool wallpaperReady: false
      property string errorReason: ""
      property int _front: 0
      property int _pending: -1
      property int _generation: 0
      property int _candidateGeneration: -1
      property bool _animateCandidate: false
      property bool _pictureCandidate: false
      property string _displayedPath: ""
      // Kept, because the screen can be gone before this window is.
      property string _outputName: ""
      property var _acknowledgment: null
      property var _presentationConnection: null
      readonly property var _presentationWindow: drawer.Window.window
      readonly property WallpaperLayer _currentLayer: _front === 0 ? firstLayer : secondLayer
      readonly property WallpaperLayer _nextLayer: _front === 0 ? secondLayer : firstLayer
      readonly property var currentWallpaper: _currentLayer.image
      readonly property var nextWallpaper: _nextLayer.image

      // Keep both layers visible to the scene graph while a candidate decodes.
      // Its opacity stays at zero until it can present a frame.
      visible: true

      readonly property bool transitioning: transitionAnimation.running

      // Used to debounce wallpaper changes
      property string futureWallpaper: ""
      // Track the original wallpaper path being transitioned to (before caching)
      property string transitioningToOriginalPath: ""

      readonly property string fillMode: Settings.data.wallpaper.fillMode
      readonly property var parallax: Settings.data.wallpaper.parallax
      readonly property bool parallaxActive: WallpaperWorkspace.parallaxActive(parallax.enabled, CompositorService.isNiri, Settings.data.wallpaper.useSolidColor)
      readonly property real parallaxOffset: WallpaperWorkspace.parallaxOffset(parallaxActive, CompositorService.snapshot, modelData.name, parallax.amount, parallax.invert)

      Component.onCompleted: {
        _outputName = modelData.name;
        setWallpaperInitial();
      }
      on_PresentationWindowChanged: _bindPresentation()
      onFillModeChanged: _applyFillMode()

      Component.onDestruction: {
        WallpaperService.forgetPresented(_outputName);
        _clearAcknowledgment();
        transitionAnimation.stop();
        startupTransitionTimer.stop();
        debounceTimer.stop();
        ++_generation;
        firstLayer.reset();
        secondLayer.reset();
      }

      function _unbindPresentation() {
        const fence = _presentationConnection;
        _presentationConnection = null;
        if (fence?.window) {
          fence.window.afterSynchronizing.disconnect(fence.sync);
          fence.window.frameSwapped.disconnect(fence.swap);
        }
      }

      function _clearAcknowledgment() {
        _acknowledgment = null;
        _unbindPresentation();
      }

      function _bindPresentation() {
        _unbindPresentation();
        const acknowledgment = _acknowledgment;
        const window = _presentationWindow;
        if (!acknowledgment || !window)
          return;
        let synchronized = false;
        function markSynchronized() {
          synchronized = true;
        }
        function acknowledgeSwap() {
          if (!WallpaperDrawer.canAcknowledge(synchronized, root._presentationConnection, fence, root._generation, acknowledgment.generation))
            return;
          root._clearAcknowledgment();
          WallpaperService.wallpaperProcessingComplete(modelData.name, acknowledgment.path, acknowledgment.output);
        }
        const fence = {
          window: window,
          sync: markSynchronized,
          swap: acknowledgeSwap
        };
        _presentationConnection = fence;
        // Subscribe after promotion, so any sync we observe includes the
        // promoted wallpaper. An older in-flight swap can arrive first, but
        // its render thread posts it before the new frame's sync notification.
        window.afterSynchronizing.connect(fence.sync);
        window.frameSwapped.connect(fence.swap);
        window.update();
      }

      // External state management
      Connections {
        target: WallpaperService
        function onWallpaperChanged(screenName, path) {
          if (screenName === modelData.name) {
            requestPreprocessedWallpaper(path);
          }
        }
      }

      Connections {
        target: CompositorService
        function onDisplayScalesChanged() {
          if (!WallpaperService.isInitialized) {
            return;
          }

          const currentPath = WallpaperService.getWallpaper(modelData.name);
          if (!currentPath || WallpaperService.isSolidColorPath(currentPath)) {
            return;
          }

          requestPreprocessedWallpaper(currentPath);
        }
      }

      color: "transparent"
      screen: modelData
      WlrLayershell.layer: WlrLayer.Background
      WlrLayershell.exclusionMode: ExclusionMode.Ignore
      WlrLayershell.namespace: "atmosphera-wallpaper-" + (screen?.name || "unknown")

      anchors {
        bottom: true
        top: true
        right: true
        left: true
      }

      Timer {
        id: debounceTimer
        interval: 333
        running: false
        repeat: false
        onTriggered: changeWallpaper()
      }

      // Delay startup transition to ensure the compositor has mapped the window
      Timer {
        id: startupTransitionTimer
        interval: 100
        running: false
        repeat: false
        onTriggered: _executeStartupTransition()
      }

      Item {
        id: drawer
        anchors.fill: parent
        clip: true
        scale: WallpaperWorkspace.parallaxScale(root.parallaxActive, root.parallax.zoom, root.parallax.autoZoom, width, parallaxTranslation.x)
        transform: Translate {
          id: parallaxTranslation
          x: root.parallaxOffset

          Behavior on x {
            enabled: root.parallaxActive
            NumberAnimation {
              duration: root.parallax.duration
              easing.type: WallpaperService.parallaxEasing(root.parallax.easing)
            }
          }
        }

        WallpaperLayer {
          id: firstLayer
          anchors.fill: parent
          fillColor: Settings.data.wallpaper.fillColor
          z: root._front === 0 ? 0 : 1
          opacity: WallpaperDrawer.layerOpacity(0, root._front, root._displayedPath, root.transitionProgress)
          onImageStatusChanged: Qt.callLater(root._settleCandidate, 0)
        }

        WallpaperLayer {
          id: secondLayer
          anchors.fill: parent
          fillColor: Settings.data.wallpaper.fillColor
          z: root._front === 1 ? 0 : 1
          opacity: WallpaperDrawer.layerOpacity(1, root._front, root._displayedPath, root.transitionProgress)
          onImageStatusChanged: Qt.callLater(root._settleCandidate, 1)
        }
      }

      // Animation for the transition progress
      NumberAnimation {
        id: transitionAnimation
        target: root
        property: "transitionProgress"
        from: 0.0
        to: 1.0
        duration: Settings.data.wallpaper.transitionDuration
        easing.type: Easing.InOutCubic
        onFinished: root._promote(true)
      }

      // ------------------------------------------------------
      function setWallpaperInitial() {
        // On startup, defer assigning wallpaper until the services are ready
        if (!WallpaperService || !WallpaperService.isInitialized) {
          Qt.callLater(setWallpaperInitial);
          return;
        }
        if (!ImageCacheService || !ImageCacheService.initialized) {
          Qt.callLater(setWallpaperInitial);
          return;
        }

        requestPreprocessedWallpaper(Settings.data.wallpaper.useSolidColor ? WallpaperService.createSolidColorPath(Settings.data.wallpaper.solidColor.toString()) : WallpaperService.getWallpaper(modelData.name));
      }

      // ------------------------------------------------------
      function requestPreprocessedWallpaper(originalPath) {
        if (!originalPath)
          return;
        ++_generation;
        _clearAcknowledgment();
        startupTransitionTimer.stop();
        debounceTimer.stop();
        if (transitioning) {
          transitionAnimation.stop();
          _promote(false);
        }
        _pending = -1;
        _nextLayer.reset();
        errorReason = "";
        futureWallpaper = String(originalPath);
        transitioningToOriginalPath = futureWallpaper;
        if (isStartupTransition)
          performStartupTransition();
        else
          debounceTimer.restart();
      }

      function _applyFillMode() {
        WallpaperDrawer.applyFillMode({
                                        transitioning: transitioning,
                                        pending: _pending,
                                        transitioningToOriginalPath: transitioningToOriginalPath,
                                        displayedPath: _displayedPath,
                                        fillMode: fillMode
                                      }, _nextLayer, _currentLayer, _startTransitionTo);
      }

      function _startTransitionTo(source, isSolidSource, animate, pictureChange) {
        _pending = 1 - _front;
        _candidateGeneration = _generation;
        _animateCandidate = animate;
        _pictureCandidate = pictureChange;
        _nextLayer.reset();
        _nextLayer.fillMode = fillMode;
        if (isSolidSource) {
          _nextLayer.solidColor = WallpaperService.getSolidColor(source);
          _nextLayer.solid = true;
          _candidateReady();
        } else {
          const scale = CompositorService.getDisplayScale(modelData.name);
          WallpaperDrawer.loadImageCandidate(nextWallpaper, source, modelData.width, modelData.height, scale, pictureChange ? !Settings.data.wallpaper.useOriginalImages : currentWallpaper.normalize);
        }
      }

      function _settleCandidate(index) {
        const outcome = WallpaperDrawer.candidateOutcome(index, _pending, _candidateGeneration, _generation, _nextLayer.solid, transitioning, nextWallpaper.status);
        WallpaperDrawer.settleCandidate(outcome, _pictureCandidate, _candidateReady, _rejectCandidate, _applyFillMode);
      }

      function _rejectCandidate() {
        errorReason = nextWallpaper.errorReason;
        Logger.w("Background", "Wallpaper unavailable:", errorReason);
        _pending = -1;
        transitioningToOriginalPath = "";
        _nextLayer.reset();
      }

      function _candidateReady() {
        wallpaperReady = true;
        function startAnimation() {
          transitionAnimation.start();
        }
        WallpaperDrawer.presentCandidate(_animateCandidate, startAnimation, _promote);
      }

      function _promote(acknowledge) {
        if (_pending < 0)
          return;
        var generation = _generation;
        var path = WallpaperDrawer.promotedPath(_pictureCandidate, transitioningToOriginalPath, _displayedPath);
        _front = _pending;
        _pending = -1;
        _displayedPath = path;
        transitionProgress = 0;
        _nextLayer.reset();
        isStartupTransition = false;
        transitioningToOriginalPath = "";
        // Also a picture that stays only because its fade was interrupted, which is never announced.
        if (_pictureCandidate)
          WallpaperService.recordPresented(_outputName, path, _currentLayer.solid ? "" : currentWallpaper.outputUrl);
        const acknowledgment = WallpaperDrawer.pictureAcknowledgment(acknowledge, _pictureCandidate, generation, path, _currentLayer.solid, currentWallpaper.outputUrl);
        if (acknowledgment) {
          _acknowledgment = acknowledgment;
          _bindPresentation();
        }
        if (acknowledge)
          _applyFillMode();
      }

      // ------------------------------------------------------
      // Main method that actually trigger the wallpaper change
      function changeWallpaper() {
        WallpaperDrawer.stagePicture(futureWallpaper, Settings.data.wallpaper.transitionType, isStartupTransition, Settings.data.wallpaper.skipStartupTransition, WallpaperService.isSolidColorPath, _startTransitionTo, Math.random);
      }

      // ------------------------------------------------------
      // Dedicated function for startup animation
      // Sets up transition params, then defers the actual animation
      // to allow the compositor time to map the window.
      function performStartupTransition() {
        startupTransitionTimer.restart();
      }

      // Actually kick off the startup transition after the delay
      function _executeStartupTransition() {
        changeWallpaper();
      }
    }
  }
}
