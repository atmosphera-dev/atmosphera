pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import "../../../Helpers/WallpaperSelection.js" as WallpaperSelection
import qs.Commons
import qs.Portals
import qs.Services.UI
import qs.Widgets

ColumnLayout {
  id: root
  property var feedback: null

  HostTooltip {
    id: warningTooltip
    api: root.feedback
  }

  property string selectedDirectory: ""
  property string selectedWallpaper: ""
  // The automatic choice made while nothing was picked.
  property string suggestedWallpaper: ""
  property string _validatedPath: ""
  readonly property string acceptedSuggestion: WallpaperSelection.acceptedSuggestion(suggestedWallpaper, selectedWallpaper, _validatedPath, Settings.preprocessPath(selectedDirectory))
  property string previewCachedPath: ""
  property var _previewRequest: null
  property int _previewGeneration: 0
  property string previewState: "idle"
  property string errorReason: ""

  signal directoryChanged(string directory)
  signal wallpaperChanged(string wallpaper)
  // The automatic choice Finish may apply, or nothing.
  signal suggestionChanged(string wallpaper)

  onAcceptedSuggestionChanged: suggestionChanged(acceptedSuggestion)
  onSelectedDirectoryChanged: withdrawSuggestion()
  onSelectedWallpaperChanged: {
    if (selectedWallpaper !== previewCachedPath) {
      requestPreview(selectedWallpaper, false);
    } else {
      retirePreview();
      errorReason = "";
      previewState = selectedWallpaper && visible ? "ready" : "idle";
    }
  }
  onVisibleChanged: if (!visible)
                      retirePreview()
                    else if (selectedWallpaper !== previewCachedPath)
                      requestPreview(selectedWallpaper, false)
  Component.onDestruction: retirePreview()

  spacing: Style.marginL

  // Preview requests have this step's lifetime, not the singleton's lifetime.
  // A failed candidate keeps the last validated preview and user selection.
  function selectWallpaper(path) {
    // A pick ends the automatic choice, even while it is loading.
    suggestedWallpaper = "";
    requestPreview(path, true);
  }
  function retirePreview() {
    ++_previewGeneration;
    _previewRequest?.cancel();
    _previewRequest = null;
  }
  function requestPreview(path, userSelection) {
    retirePreview();
    errorReason = "";
    previewState = WallpaperSelection.previewState(path, visible);
    if (!path && !userSelection)
      previewCachedPath = "";
    if (previewState !== "loading")
      return;
    const generation = _previewGeneration;
    _previewRequest = ImageCacheService.validateLocalImage(path, function finishPreview(output, success, detail) {
      const outcome = WallpaperSelection.previewOutcome(generation, root._previewGeneration, output, success, detail);
      if (outcome === null)
        return;
      root._previewRequest = null;
      root.errorReason = outcome.reason;
      root.previewState = outcome.state;
      if (success) {
        root.previewCachedPath = outcome.cachedPath;
        root._validatedPath = path;
        if (userSelection) {
          root.selectedWallpaper = path;
          root.wallpaperChanged(path);
        }
      } else if (path === root._validatedPath) {
        root._validatedPath = "";
      }
    });
  }

  // Large preview area
  Rectangle {
    Layout.fillWidth: true
    Layout.fillHeight: true
    Layout.minimumHeight: 180
    color: AtmoColor.mSurfaceVariant
    radius: Style.radiusL

    // Image with rounded corners
    NImageRounded {
      tooltipApi: root.feedback
      anchors.fill: parent
      visible: previewCachedPath !== ""
      imagePath: previewCachedPath
      radius: Style.radiusL
      borderColor: previewCachedPath !== "" ? AtmoColor.mPrimary : AtmoColor.mOutline
      borderWidth: previewCachedPath !== "" ? 2 : 1
      imageFillMode: Image.PreserveAspectCrop
      animationIntent: "still"
      active: root.visible
    }

    AtmoIcon {
      id: previewWarning
      objectName: "wallpaperPreviewWarning"
      anchors.right: parent.right
      anchors.bottom: parent.bottom
      anchors.margins: Style.marginS
      visible: root.previewState === "unavailable"
      icon: Icon.warning
      color: AtmoColor.mError
      Accessible.name: I18n.tr("widgets.file-picker.preview-unavailable")
      Accessible.description: root.errorReason
      HoverHandler {
        onHoveredChanged: {
          if (hovered)
            warningTooltip.show(previewWarning, I18n.tr("widgets.file-picker.preview-unavailable") + ": " + root.errorReason);
          else
            warningTooltip.hide(previewWarning);
        }
      }
    }

    ColumnLayout {
      anchors.centerIn: parent
      spacing: Style.marginL
      visible: selectedWallpaper === ""

      Rectangle {
        Layout.alignment: Qt.AlignHCenter
        width: 64
        height: 64
        radius: width / 2
        color: AtmoColor.mPrimary

        AtmoIcon {
          icon: Icon.featured
          pointSize: Style.fontSizeXXL
          color: AtmoColor.mOnPrimary
          anchors.centerIn: parent
        }
      }

      NText {
        text: I18n.tr("setup.wallpaper.select-prompt")
        pointSize: Style.fontSizeL
        color: AtmoColor.mOnSurfaceVariant
        Layout.alignment: Qt.AlignHCenter
        font.weight: Style.fontWeightMedium
      }
    }

    Behavior on border.color {
      ColorAnimation {
        duration: Style.animationFast
      }
    }
  }

  // Wallpaper gallery strip
  Item {
    Layout.fillWidth: true
    Layout.preferredHeight: 92
    visible: filteredWallpapers.length > 0

    NScrollView {
      id: galleryScroll
      anchors.fill: parent
      horizontalPolicy: ScrollBar.AsNeeded
      verticalPolicy: ScrollBar.AlwaysOff
      showGradientMasks: false
      reserveScrollbarSpace: false

      // Enable vertical mouse wheel to scroll the horizontal strip by moving contentX
      WheelHandler {
        target: galleryScroll.contentItem
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onWheel: event => {
          const flick = galleryScroll.contentItem;
          if (!flick)
            return;
          const delta = event.pixelDelta.x !== 0 || event.pixelDelta.y !== 0 ? (event.pixelDelta.y !== 0 ? event.pixelDelta.y : event.pixelDelta.x) : (event.angleDelta.y !== 0 ? event.angleDelta.y : event.angleDelta.x);
          // Move opposite of wheel to scroll content to the right for wheel down
          const step = -delta;
          const maxX = Math.max(0, flick.contentWidth - flick.width);
          let newX = flick.contentX + step;
          if (newX < 0)
            newX = 0;
          if (newX > maxX)
            newX = maxX;
          flick.contentX = newX;
          event.accepted = true;
        }
      }

      RowLayout {
        spacing: Style.marginM
        height: parent.height

        Repeater {
          model: filteredWallpapers
          delegate: Item {
            id: thumbDelegate
            required property var modelData
            readonly property int baseWidth: 120
            readonly property int baseHeight: 80
            readonly property int thumbRadius: Style.radiusM

            Layout.preferredWidth: baseWidth
            Layout.preferredHeight: baseHeight

            // Static, lifetime-bound shared thumbnail; recognition is not success.
            NImageRounded {
              id: thumbImage
              tooltipApi: root.feedback
              anchors.fill: parent
              imagePath: modelData
              animationIntent: "still"
              normalize: true
              active: root.visible
              radius: thumbDelegate.thumbRadius
              borderColor: selectedWallpaper === modelData ? AtmoColor.mPrimary : AtmoColor.mOutline
              borderWidth: selectedWallpaper === modelData ? 2 : 1
              imageFillMode: Image.PreserveAspectCrop
              fallbackIcon: "image"
              fallbackIconSize: Style.fontSizeL
            }

            // Loading state; NImageRounded owns the fallback and warning on error.
            Rectangle {
              anchors.fill: parent
              color: AtmoColor.mSurfaceVariant
              radius: thumbDelegate.thumbRadius
              visible: thumbImage.status === Image.Loading

              AtmoIcon {
                icon: Icon.image
                pointSize: Style.fontSizeL
                color: AtmoColor.mOnSurfaceVariant
                anchors.centerIn: parent
              }
            }

            NBusyIndicator {
              anchors.centerIn: parent
              visible: thumbImage.status === Image.Loading
              running: visible
              size: 18
            }

            // Hover overlay
            Rectangle {
              anchors.fill: parent
              radius: thumbDelegate.thumbRadius
              color: AtmoColor.mPrimary
              opacity: hoverHandler.hovered ? 0.1 : 0
              Behavior on opacity {
                NumberAnimation {
                  duration: Style.animationFast
                }
              }
            }

            // Selection badge
            Rectangle {
              visible: selectedWallpaper === modelData
              anchors.right: parent.right
              anchors.bottom: parent.bottom
              anchors.margins: 6
              width: 24
              height: 24
              radius: width / 2
              color: AtmoColor.mPrimary

              AtmoIcon {
                icon: Icon.check
                pointSize: Style.fontSizeS
                color: AtmoColor.mOnPrimary
                anchors.centerIn: parent
              }
            }

            HoverHandler {
              id: hoverHandler
            }

            TapHandler {
              onTapped: {
                root.selectWallpaper(modelData);
              }
            }
          }
        }
      }
    }
  }

  // Helpful info card
  Rectangle {
    Layout.fillWidth: true
    Layout.preferredHeight: 80
    color: AtmoColor.mSurfaceVariant
    radius: Style.radiusM
    opacity: 0.4
    visible: filteredWallpapers.length === 0

    RowLayout {
      anchors.fill: parent
      anchors.margins: Style.marginL
      spacing: Style.marginM

      AtmoIcon {
        icon: Icon.folderOpen
        pointSize: Style.fontSizeL
        color: AtmoColor.mOnSurfaceVariant
      }

      ColumnLayout {
        Layout.fillWidth: true
        spacing: Style.marginXS
        NText {
          text: filteredWallpapers.length === 0 && selectedDirectory !== "" ? I18n.tr("setup.wallpaper.none-in-dir") : I18n.tr("setup.wallpaper.no-dir")
          pointSize: Style.fontSizeM
          font.weight: Style.fontWeightBold
          color: AtmoColor.mOnSurfaceVariant
        }
        NText {
          text: selectedDirectory !== "" ? I18n.tr("setup.wallpaper.no-valid", {
                                                     "dir": selectedDirectory
                                                   }) : I18n.tr("setup.wallpaper.choose-dir")
          pointSize: Style.fontSizeS
          color: AtmoColor.mOnSurfaceVariant
          wrapMode: Text.WordWrap
          Layout.fillWidth: true
          opacity: 0.8
        }
      }
    }
  }

  // Directory selection
  ColumnLayout {
    Layout.fillWidth: true
    spacing: Style.marginM

    NTextInputButton {
      id: wallpaperPathInput
      tooltipApi: root.feedback
      label: I18n.tr("setup.wallpaper.dir-label")
      description: I18n.tr("setup.wallpaper.dir-description")
      text: selectedDirectory
      buttonIcon: "folder-open"
      buttonTooltip: I18n.tr("setup.wallpaper.dir-browse")
      Layout.fillWidth: true
      onInputTextChanged: text => {
        // The field also reports the folder it is given.
        if (text === selectedDirectory)
          return;
        selectedDirectory = text;
        directoryChanged(text);
      }
      onButtonClicked: directoryPicker.open()
    }
  }

  readonly property var filteredWallpapers: WallpaperLibrary.configuredWallpaperPaths(selectedDirectory, Screen.name)

  // The suggestion belongs to the folder it came from.
  function withdrawSuggestion() {
    if (suggestedWallpaper === "")
      return;
    suggestedWallpaper = "";
    selectedWallpaper = "";
    Qt.callLater(initializeSelection);
  }

  // Forget what was chosen and offer a picture from this folder.
  function restart(directory) {
    selectedDirectory = directory;
    selectedWallpaper = "";
    // Also ends a pick that is still loading.
    requestPreview("", false);
    Qt.callLater(initializeSelection);
  }

  function initializeSelection() {
    // Until the scan ends, the rows can still belong to the previous folder.
    if (WallpaperLibrary.scanning)
      return;
    // With nothing marked, only a pick can be loading. It goes first.
    if (_previewRequest)
      return;
    const path = WallpaperSelection.initialSelection(selectedWallpaper, filteredWallpapers, Screen.name, WallpaperLibrary.currentPath);
    if (path !== selectedWallpaper) {
      suggestedWallpaper = path;
      selectedWallpaper = path;
    }
  }

  // A refresh announces the old rows once more just before it scans.
  onFilteredWallpapersChanged: Qt.callLater(initializeSelection)
  Component.onCompleted: initializeSelection()

  PortalFilePicker {
    id: directoryPicker
    selectionMode: "folders"
    title: I18n.tr("setup.wallpaper.dir-select-title")
    initialPath: selectedDirectory || Quickshell.env("HOME") + "/Pictures"
    onAccepted: paths => {
      if (paths.length > 0) {
        selectedDirectory = paths[0];
        directoryChanged(paths[0]);
      }
    }
  }
}
