pragma ComponentBehavior: Bound

import Qt.labs.folderlistmodel
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "PictureNames.js" as PictureNames
import qs.Widgets

FocusScope {
  id: root

  required property var pluginApi
  required property string screenName
  required property string filterText
  required property bool active

  readonly property var theme: pluginApi.theme
  readonly property var entries: PictureNames.filteredPictures(pictures, pictures.count, root.filterText, pluginApi.wallpaper.favoritePaths)

  FolderListModel {
    id: pictures
    // Resolve beside the serving entry, including for a working copy.
    folder: Qt.resolvedUrl(".")
    nameFilters: ["*.avif", "*.bmp", "*.gif", "*.heic", "*.heif", "*.jpeg", "*.jpg", "*.jxl", "*.png", "*.tif", "*.tiff", "*.webp"]
    showDirs: false
    caseSensitive: false
  }

  GridView {
    id: grid
    anchors.fill: parent
    clip: true
    focus: true
    keyNavigationEnabled: false
    cellWidth: width / Math.max(1, Math.floor(width / (root.theme.baseWidgetSize * 4)))
    cellHeight: cellWidth * 0.67 + root.theme.marginL + root.theme.fontSizeS
    model: root.entries

    function handleKey(event) {
      const command = root.pluginApi.wallpaper.navigationCommand(event);
      switch (command) {
      case "up":
        moveCurrentIndexUp();
        return true;
      case "down":
        moveCurrentIndexDown();
        return true;
      case "left":
        moveCurrentIndexLeft();
        return true;
      case "right":
        moveCurrentIndexRight();
        return true;
      case "activate":
      case "space":
        if (currentItem && !event.isAutoRepeat)
          root.pluginApi.wallpaper.request(currentItem.modelData.path);
        return true;
      }
      const pageSize = Math.max(1, Math.floor(width / cellWidth)) * Math.max(1, Math.floor(height / cellHeight));
      const next = PictureNames.navigationIndex(command, currentIndex, count, pageSize);
      if (next < 0)
        return false;
      currentIndex = next;
      positionViewAtIndex(next, GridView.Contain);
      return true;
    }

    Keys.onPressed: event => event.accepted = grid.handleKey(event)

    ScrollBar.vertical: ScrollBar {}

    delegate: Item {
      id: tile
      required property int index
      required property var modelData
      width: grid.cellWidth
      height: grid.cellHeight

      ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.theme.marginS
        spacing: root.theme.marginXS

        Item {
          Layout.fillWidth: true
          Layout.fillHeight: true

          NImageRounded {
            anchors.fill: parent
            imagePath: tile.modelData.path
            active: root.active
            animationIntent: "still"
            fallbackIcon: "image"
            radius: root.theme.radiusM
            imageFillMode: Image.PreserveAspectCrop
            borderWidth: root.theme.borderS
            borderColor: grid.activeFocus && grid.currentIndex === tile.index ? root.theme.mPrimary : root.theme.mOutline
            TapHandler {
              onTapped: root.pluginApi.wallpaper.request(tile.modelData.path)
            }
          }

          NWallpaperFavorite {
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.margins: root.theme.marginXS
            wallpaper: root.pluginApi.wallpaper
            path: tile.modelData.path
          }
        }

        NText {
          Layout.fillWidth: true
          text: tile.modelData.name
          pointSize: root.theme.fontSizeS
          elide: Text.ElideRight
          TapHandler {
            onTapped: root.pluginApi.wallpaper.request(tile.modelData.path)
          }
        }
      }
    }
  }
}
