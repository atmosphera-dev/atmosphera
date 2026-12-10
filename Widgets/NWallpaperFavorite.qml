pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import "../Helpers/WallpaperFavorites.js" as Favorites
import qs.Commons

RowLayout {
  id: root
  required property var wallpaper
  property string path: ""
  readonly property var favorite: wallpaper?.favorite(path) ?? null
  readonly property bool favoriteOn: favorite !== null
  readonly property bool nextOn: Favorites.favoriteIntent(favorite?.appearance, wallpaper?.favoriteAppearance, wallpaper?.favoriteLinkedAppearances)
  spacing: Style.marginXS

  function activate() {
    if (path)
      wallpaper?.setFavorite(path, nextOn);
  }

  // The folder browser owns pointer input at viewport level. The grid that
  // has no viewport router uses the same button's ordinary click instead.
  function handleTap(position) {
    if (star.contains(star.mapFromItem(root, position)))
      activate();
  }

  Rectangle {
    visible: !!root.favorite?.paletteColors?.length
    implicitWidth: palette.implicitWidth + Style.margin2XS
    implicitHeight: palette.implicitHeight + Style.margin2XS
    color: AtmoColor.mSurface
    radius: height / 2

    Row {
      id: palette
      anchors.centerIn: parent
      spacing: Style.margin2XS

      AtmoIcon {
        visible: root.wallpaper?.favoriteLinkedAppearances ?? false
        icon: root.favorite?.appearance === "dark" ? "dark-mode" : "sun"
        pointSize: Style.fontSizeXS
        color: AtmoColor.mOnSurface
      }

      Repeater {
        model: root.favorite?.paletteColors ?? []
        Rectangle {
          required property color modelData
          anchors.verticalCenter: parent.verticalCenter
          width: Style.fontSizeXS
          height: width
          radius: width / 2
          color: modelData
        }
      }
    }
    MouseArea {
      anchors.fill: parent
    }
  }

  AtmoIconButton {
    id: star
    objectName: "wallpaperFavoriteButton"
    baseSize: Style.baseWidgetSize * 0.75
    customRadius: buttonSize / 2
    icon: root.favoriteOn ? "star-filled" : "star"
    colorBg: root.favoriteOn ? AtmoColor.mPrimary : AtmoColor.mSurface
    colorFg: root.favoriteOn ? AtmoColor.mOnPrimary : AtmoColor.mOnSurfaceVariant
    tooltipText: I18n.tr(root.nextOn ? "wallpaper.panel.add-favorite" : "wallpaper.panel.remove-favorite")
    Accessible.role: Accessible.Button
    Accessible.name: tooltipText
    Accessible.onPressAction: root.activate()
    onClicked: root.activate()
  }
}
