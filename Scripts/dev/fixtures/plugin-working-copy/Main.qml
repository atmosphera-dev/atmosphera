import QtQuick
import "util.js" as Util

Column {
  required property var pluginApi
  readonly property alias labelText: label.text
  readonly property alias labelVisible: label.visible
  readonly property url imageSource: Qt.resolvedUrl(image.source)
  readonly property bool imageReady: image.status === Image.Ready && image.visible
  readonly property string utilMarker: Util.marker()

  Label {
    id: label
  }
  Image {
    id: image
    source: "pixel.svg"
  }
}
