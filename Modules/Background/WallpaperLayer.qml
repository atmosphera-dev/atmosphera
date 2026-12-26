import QtQuick
import "../../Helpers/WallpaperDrawer.js" as WallpaperDrawer
import qs.Widgets

Item {
  id: root

  property string fillMode: "crop"
  property color fillColor: "black"
  property bool solid: false
  property color solidColor: "black"
  property alias image: picture
  readonly property int imageStatus: picture.status

  // The fill color occupies only the bands outside the image. An opaque
  // rectangle across the whole layer would erase transparent source pixels.
  readonly property real bandX: WallpaperDrawer.bandExtent(solid, width, picture.paintedWidth)
  readonly property real bandY: WallpaperDrawer.bandExtent(solid, height, picture.paintedHeight)
  readonly property color bandColor: Qt.rgba(fillColor.r, fillColor.g, fillColor.b, 1)

  function reset() {
    WallpaperDrawer.resetLayer(root, picture);
  }

  Rectangle {
    anchors.fill: parent
    visible: root.solid
    color: Qt.rgba(root.solidColor.r, root.solidColor.g, root.solidColor.b, 1)
  }

  Rectangle {
    anchors.left: parent.left
    anchors.top: parent.top
    anchors.bottom: parent.bottom
    width: root.bandX
    color: root.bandColor
  }

  Rectangle {
    anchors.right: parent.right
    anchors.top: parent.top
    anchors.bottom: parent.bottom
    width: root.bandX
    color: root.bandColor
  }

  Rectangle {
    x: root.bandX
    width: root.width - 2 * root.bandX
    anchors.top: parent.top
    height: root.bandY
    color: root.bandColor
  }

  Rectangle {
    x: root.bandX
    width: root.width - 2 * root.bandX
    anchors.bottom: parent.bottom
    height: root.bandY
    color: root.bandColor
  }

  AtmoImage {
    id: picture
    anchors.fill: parent
    active: false
    animationIntent: "still"
    smooth: true
    mipmap: false
    fillMode: WallpaperDrawer.imageFill(root.fillMode)
  }
}
