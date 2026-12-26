// SPDX-License-Identifier: MIT
// Wallpaper Carousel by yngwe, based on the picker by ilyamiro.

import QtQuick
import QtQuick.Effects
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "../../../Helpers/ViewportGeometry.js" as ViewportGeometry
import "../../../Helpers/WallpaperCarouselModel.js" as CarouselModel
import qs.Commons
import qs.Services.Compositor
import qs.Services.UI
import qs.Widgets

Item {
  id: root

  readonly property var cfg: Settings.data.wallpaper.carousel
  readonly property string screenName: overlay.screen?.name ?? ""
  readonly property var entries: WallpaperLibrary.entries(screenName)
  readonly property string _carouselMode: cfg.carouselMode
  property string _displayMode: "wrap"
  readonly property bool _isInfinite: _displayMode === "infinite"
  readonly property bool _wrapsIndex: _displayMode !== "standard"
  readonly property var _currentView: _isInfinite ? pathView : listView
  property bool _syncing: false

  onEntriesChanged: if (overlay.visible)
                      Qt.callLater(_syncStableModel)
  on_CarouselModeChanged: if (overlay.visible)
                            Qt.callLater(_syncStableModel)

  ListModel {
    id: stableModel
  }

  function _populateStableModel(entries, preserveSelection) {
    // Snapshot the outgoing model's highlight before replacing the view.
    const savedPath = CarouselModel.highlightPath(stableModel, _currentView.currentIndex, preserveSelection);

    _syncing = true;
    _displayMode = _carouselMode;
    stableModel.clear();
    const targetCount = CarouselModel.rowCount(entries.length, _isInfinite, pathView.width, carousel.itemWidth);
    for (let i = 0; i < targetCount; i++)
      stableModel.append(entries[i % entries.length]);

    if (savedPath) {
      const index = CarouselModel.pathIndex(stableModel, savedPath);
      if (index >= 0)
        _currentView.currentIndex = index;
    }
    _syncing = false;
  }

  function _syncStableModel(preserveSelection = true) {
    if (!overlay.visible)
      return;
    _populateStableModel(CarouselModel.modelRows(root.entries), preserveSelection);
    carousel.tryFocus();
  }

  // ── Public API ────────────────────────────────────────────────────────────
  function toggle() {
    if (overlay.visible)
      close();
    else
      open();
  }

  function open() {
    carousel.initialFocusSet = false;
    const focusedScreen = CompositorService.getFocusedScreen() || Quickshell.screens[0];
    if (focusedScreen)
      overlay.screen = focusedScreen;
    overlay.visible = true;
    _syncStableModel(false);
    root._currentView.forceActiveFocus();
    Qt.callLater(function focusActiveView() {
      root._currentView.forceActiveFocus();
    });
  }

  function close() {
    overlay.visible = false;
    stableModel.clear();
  }

  function cycle(direction: int): string {
    const v = root._currentView;
    if (!overlay.visible) {
      open();
      return "opened:" + v.currentIndex;
    }
    if (direction > 0)
      v.incrementCurrentIndex();
    else
      v.decrementCurrentIndex();
    return "index:" + v.currentIndex;
  }

  function handleViewKey(event, view, infinite) {
    const action = CarouselModel.keyAction(event.key, carousel.confirmingIndex, infinite);
    if (!action)
      return;
    switch (action) {
    case "close":
      close();
      break;
    case "previous":
    case "next":
    {
      const forward = action === "next";
      const index = infinite ? null : CarouselModel.listStep(view.currentIndex, view.count, forward, _wrapsIndex);
      if (index === null) {
        if (forward)
          view.incrementCurrentIndex();
        else
          view.decrementCurrentIndex();
      } else if (index !== view.currentIndex) {
        view.currentIndex = index;
      }
      break;
    }
    case "first":
      view.currentIndex = 0;
      break;
    case "last":
      view.currentIndex = view.count - 1;
      break;
    case "pick":
      if (view.currentItem)
        view.currentItem.pickWallpaper();
      break;
    }
    event.accepted = true;
  }

  // Retain the plugin IPC target for existing keybinds.
  IpcHandler {
    target: "wallpaperCarousel"
    function toggle(): string {
      root.toggle();
      return overlay.visible ? "opened" : "closed";
    }
    function open(): string {
      if (!overlay.visible)
        root.open();
      return "opened";
    }
    function close(): string {
      if (overlay.visible)
        root.close();
      return "closed";
    }
    function cycleNext(): string {
      return root.cycle(+1);
    }
    function cyclePrevious(): string {
      return root.cycle(-1);
    }
  }

  // ── Fullscreen overlay window ─────────────────────────────────────────────
  PanelWindow {
    id: overlay
    visible: false
    color: "transparent"

    WlrLayershell.namespace: "atmosphera:wallpaperCarousel"
    WlrLayershell.layer: WlrLayershell.Overlay
    WlrLayershell.exclusiveZone: -1
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive

    anchors {
      top: true
      left: true
      right: true
      bottom: true
    }

    Rectangle {
      anchors.fill: parent
      color: "#CC000000"
      opacity: overlay.visible ? carousel.overlayOpacity / 100 : 0
      Behavior on opacity {
        NumberAnimation {
          duration: 150
        }
      }
    }

    MouseArea {
      anchors.fill: parent
      enabled: overlay.visible && carousel.confirmingIndex < 0
      onClicked: root.close()
    }

    // ── Carousel ──────────────────────────────────────────────────────────
    Item {
      id: carousel
      anchors.fill: parent
      opacity: overlay.visible ? 1 : 0
      Behavior on opacity {
        NumberAnimation {
          duration: 150
        }
      }

      property bool initialFocusSet: false

      function tryFocus() {
        if (initialFocusSet || root._syncing || !overlay.visible)
          return;

        const currentFile = WallpaperLibrary.currentPath(root.screenName);
        const v = root._currentView;
        const safeIndex = CarouselModel.focusIndex(stableModel, currentFile, v.count);
        if (safeIndex >= 0) {
          v.currentIndex = safeIndex;
          if (!root._isInfinite)
            v.positionViewAtIndex(safeIndex, ListView.Center);
          initialFocusSet = true;
        }

        carousel.heldIndex = -1;
        holdTimer.start();
      }

      // The saved size, made smaller only where the selected tile would be cut off.
      readonly property int preferredWidth: parseInt(root.cfg.itemWidth) || 300
      readonly property int preferredHeight: parseInt(root.cfg.itemHeight) || 420
      readonly property real tileFit: fitOf(preferredWidth * (expandSelected ? expandMultiplier : 1), preferredHeight)
      readonly property int itemWidth: Math.max(1, Math.floor(preferredWidth * tileFit))
      readonly property int itemHeight: Math.max(1, Math.floor(preferredHeight * tileFit))
      readonly property real heldFit: fitOf(width * holdExpandRatio, height * holdExpandRatio)
      readonly property real heldWidth: width * holdExpandRatio * heldFit
      readonly property real heldHeight: height * holdExpandRatio * heldFit

      // How much a tile of this size has to shrink so that it is whole while selected.
      function fitOf(tileWidth, tileHeight) {
        const shown = CarouselModel.tileFootprint(tileWidth, tileHeight, selectedScale, skewFactor);
        return ViewportGeometry.fitScale(shown.width, shown.height, width || Infinity, height || Infinity);
      }

      readonly property int borderWidth: (root.cfg.borderWidth !== undefined) ? parseInt(root.cfg.borderWidth) : 3
      readonly property int overlayOpacity: (root.cfg.overlayOpacity !== undefined) ? parseInt(root.cfg.overlayOpacity) : 80
      readonly property int cornerRadius: (root.cfg.cornerRadius !== undefined) ? parseInt(root.cfg.cornerRadius) : 0
      readonly property bool enableRounding: cornerRadius > 0
      readonly property real skewFactor: -0.35
      readonly property int _baseWallpaperCount: root.entries.length

      readonly property real selectedScale: CarouselModel.selectedScale(root.cfg.selectedScale)
      readonly property bool expandSelected: !!(root.cfg.expandSelected === true || root.cfg.expandSelected === "true")
      readonly property real expandMultiplier: ((root.cfg.expandMultiplier !== undefined) ? parseInt(root.cfg.expandMultiplier) : 120) / 100.0
      readonly property bool enableHoldExpand: !!(root.cfg.enableHoldExpand === true || root.cfg.enableHoldExpand === "true")
      readonly property real holdExpandRatio: ((root.cfg.holdExpandRatio !== undefined) ? parseFloat(root.cfg.holdExpandRatio) : 35.0) / 100.0
      readonly property int holdDelay: (root.cfg.holdDelay !== undefined) ? parseInt(root.cfg.holdDelay) : 1500

      property int heldIndex: -1

      Timer {
        id: holdTimer
        interval: carousel.holdDelay
        onTriggered: carousel.heldIndex = CarouselModel.holdIndex(carousel.enableHoldExpand, root._currentView.currentIndex, carousel.heldIndex)
      }

      property int confirmingIndex: -1

      function confirmPick(idx, path) {
        confirmingIndex = idx;
        confirmTimer.start();
        if (path) {
          WallpaperLibrary.applyManual(WallpaperLibrary.entry(path), root.screenName, {
                                         restoreFavoriteTheme: false
                                       });
        }
      }

      Timer {
        id: confirmTimer
        interval: 300
        onTriggered: {
          carousel.confirmingIndex = -1;
          root.close();
        }
      }

      // ── Shared delegate ───────────────────────────────────────────────
      Component {
        id: carouselDelegate

        Item {
          id: delegateRoot
          width: carousel.itemWidth
          height: carousel.itemHeight
          anchors.verticalCenter: parent ? parent.verticalCenter : undefined

          required property int index
          required property string filePath
          required property string fileUrl

          readonly property bool isCurrent: root._isInfinite ? PathView.isCurrentItem : ListView.isCurrentItem

          readonly property int distFromCenter: CarouselModel.distance(index, root._currentView.currentIndex, root._isInfinite, stableModel.count)

          readonly property real falloff: 1.0 / (1.0 + distFromCenter * distFromCenter)

          readonly property real _dupeFade: CarouselModel.duplicateOpacity(index, root._currentView.currentIndex, root._isInfinite, carousel._baseWallpaperCount, stableModel.count)

          z: carousel.confirmingIndex === index ? 100 : isCurrent ? 10 : Math.max(1, 10 - distFromCenter)

          function pickWallpaper() {
            if (carousel.confirmingIndex >= 0)
              return;
            carousel.confirmPick(index, filePath);
          }

          MouseArea {
            id: delegateMouseArea
            x: carousel.skewFactor * carousel.itemHeight / 2
            width: parent.width
            height: parent.height
            hoverEnabled: true
            onClicked: delegateRoot.pickWallpaper()
          }

          readonly property real extraSpace: carousel.itemWidth * carousel.expandMultiplier - carousel.itemWidth
          readonly property real heldExtraSpace: carousel.heldWidth - carousel.itemWidth

          readonly property real visualXOffset: CarouselModel.visualOffset(index, root._currentView.currentIndex, root._isInfinite, stableModel.count, distFromCenter, carousel.expandSelected, carousel.heldIndex, extraSpace, heldExtraSpace)

          Item {
            anchors.verticalCenter: parent.verticalCenter
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.horizontalCenterOffset: visualXOffset

            readonly property bool isConfirmed: carousel.confirmingIndex === delegateRoot.index
            readonly property bool isHeld: carousel.heldIndex === delegateRoot.index

            width: isHeld ? carousel.heldWidth : ((carousel.expandSelected && isCurrent) ? (carousel.itemWidth * carousel.expandMultiplier) : carousel.itemWidth)
            height: isHeld ? carousel.heldHeight : parent.height

            Behavior on anchors.horizontalCenterOffset {
              NumberAnimation {
                duration: 400
                easing.type: Easing.InOutCubic
              }
            }
            Behavior on width {
              NumberAnimation {
                duration: 400
                easing.type: Easing.InOutCubic
              }
            }
            Behavior on height {
              NumberAnimation {
                duration: 400
                easing.type: Easing.InOutCubic
              }
            }

            readonly property bool isOtherConfirming: carousel.confirmingIndex >= 0 && !isConfirmed
            readonly property bool isHovered: delegateMouseArea.containsMouse && carousel.confirmingIndex < 0

            scale: CarouselModel.cardScale(isConfirmed, isOtherConfirming, isHovered, delegateRoot.falloff, carousel.selectedScale)
            opacity: CarouselModel.cardOpacity(isConfirmed, isOtherConfirming, isHovered, delegateRoot.falloff, delegateRoot._dupeFade)
            layer.enabled: opacity < 1 && opacity > 0 && !isConfirmed

            Behavior on scale {
              NumberAnimation {
                duration: 300
                easing.type: Easing.OutBack
              }
            }
            Behavior on opacity {
              NumberAnimation {
                duration: 300
              }
            }

            transform: Matrix4x4 {
              property real s: carousel.skewFactor
              matrix: Qt.matrix4x4(1, s, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
            }

            Item {
              anchors.fill: parent

              Rectangle {
                id: cornerMask
                width: parent.width
                height: parent.height
                radius: carousel.cornerRadius
                visible: false
                layer.enabled: true
              }

              layer.enabled: carousel.enableRounding
              layer.effect: MultiEffect {
                maskEnabled: true
                maskSource: cornerMask
                maskSpreadAtMin: 1.0
                maskThresholdMin: 0.5
              }

              AtmoImage {
                anchors.fill: parent
                source: delegateRoot.fileUrl
                sourceSize: (carousel.heldIndex === delegateRoot.index) ? Qt.size(width, height) : Qt.size(carousel.itemWidth, carousel.itemHeight)
                fillMode: Image.Stretch
                visible: innerImage.status === Image.Ready
              }

              Item {
                anchors.fill: parent
                anchors.margins: carousel.borderWidth
                visible: innerImage.status === Image.Ready

                Rectangle {
                  anchors.fill: parent
                  color: "black"
                }
                clip: true

                AtmoImage {
                  id: innerImage
                  anchors.centerIn: parent
                  anchors.horizontalCenterOffset: -50
                  width: parent.width + (parent.height * Math.abs(carousel.skewFactor)) + 50
                  height: parent.height
                  fillMode: Image.PreserveAspectCrop
                  source: delegateRoot.fileUrl
                  sourceSize: (carousel.heldIndex === delegateRoot.index) ? Qt.size(width, height) : Qt.size(carousel.itemWidth, carousel.itemHeight)

                  transform: Matrix4x4 {
                    property real s: -carousel.skewFactor
                    matrix: Qt.matrix4x4(1, s, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)
                  }
                }
              }

              // A wallpaper that cannot be displayed is labelled.
              AtmoIcon {
                anchors.centerIn: parent
                visible: innerImage.imageState === "unavailable"
                icon: "photo-off"
                pointSize: Style.fontSizeXXL
                color: AtmoColor.mError
                Accessible.name: I18n.tr("widgets.file-picker.preview-unavailable")
                Accessible.description: innerImage.errorReason
              }
            }
          }
        }
      }

      // ── PathView — looping ────────────────────────────────────────────
      PathView {
        id: pathView
        anchors.fill: parent
        visible: root._isInfinite

        model: root._isInfinite ? stableModel : null
        delegate: carouselDelegate

        pathItemCount: Math.max(1, Math.min(stableModel.count, Math.ceil(width / carousel.itemWidth) + 4))
        cacheItemCount: 4

        preferredHighlightBegin: 0.5
        preferredHighlightEnd: 0.5
        highlightRangeMode: PathView.StrictlyEnforceRange

        highlightMoveDuration: carousel.initialFocusSet ? 150 : 0
        movementDirection: PathView.Shortest

        focus: root._isInfinite && overlay.visible

        Keys.onPressed: event => root.handleViewKey(event, pathView, true)

        onCountChanged: carousel.tryFocus()
        onCurrentIndexChanged: {
          carousel.heldIndex = -1;
          holdTimer.restart();
        }

        readonly property real _pathLen: pathItemCount * carousel.itemWidth
        readonly property real _pathX0: (width - _pathLen) / 2
        path: Path {
          startX: pathView._pathX0
          startY: pathView.height / 2 - carousel.itemHeight / 2
          PathLine {
            x: pathView._pathX0 + pathView._pathLen
            y: pathView.height / 2 - carousel.itemHeight / 2
          }
        }
      }

      // ── ListView — wrap / standard ────────────────────────────────────
      ListView {
        id: listView
        anchors.fill: parent
        visible: !root._isInfinite

        model: root._isInfinite ? null : stableModel
        delegate: carouselDelegate

        spacing: 0
        orientation: ListView.Horizontal
        clip: false
        cacheBuffer: 5000

        highlightRangeMode: ListView.StrictlyEnforceRange
        preferredHighlightBegin: (width / 2) - (carousel.itemWidth / 2)
        preferredHighlightEnd: (width / 2) + (carousel.itemWidth / 2)

        highlightMoveDuration: carousel.initialFocusSet ? 150 : 0

        focus: !root._isInfinite && overlay.visible

        Keys.onPressed: event => root.handleViewKey(event, listView, false)

        onCountChanged: carousel.tryFocus()
        onCurrentIndexChanged: {
          carousel.heldIndex = -1;
          holdTimer.restart();
        }
      }
    }

    Text {
      anchors.centerIn: parent
      visible: overlay.visible && !WallpaperLibrary.scanning && root.entries.length === 0
      text: I18n.tr("setup.wallpaper.none-in-dir")
      textFormat: Text.PlainText
      font.pixelSize: 24
      font.bold: true
      color: "white"
    }
  }
}
