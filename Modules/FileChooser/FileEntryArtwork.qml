import QtQuick
import "../../Services/Files/FilePaths.js" as Paths
import qs.Commons
import qs.Services.Files
import qs.Widgets

// One async artwork graph for grid, compact and details; off means no sources.
Item {
  id: root
  property alias tooltipApi: tooltipRoute.api
  readonly property string presentationIdentity: thumbnailActive ? path : ""
  HostTooltip {
    id: tooltipRoute
  }
  required property string name
  required property string path
  required property bool directory
  required property var modified
  required property var descriptor
  property bool thumbnailActive: false
  property bool compact: false
  readonly property string previewKind: directory ? "" : FileTypes.previewKind(name)
  readonly property bool previewUnavailable: thumbnail.imageState === "unavailable"
  readonly property string previewError: thumbnail.errorReason
  readonly property string previewTooltip: thumbnailActive && warningBadge.item?.hovered && previewUnavailable ? I18n.tr("widgets.file-picker.preview-unavailable") + ": " + previewError : ""
  onPreviewTooltipChanged: {
    if (previewTooltip)
      tooltipRoute.show(root, previewTooltip);
    else
      tooltipRoute.hide(root, root);
  }
  opacity: descriptor.hidden ? .5 : 1
  layer.enabled: true
  readonly property var metrics: ({
                                    width: width,
                                    height: height,
                                    opacity: opacity,
                                    face: artwork.paints.face.toString(),
                                    iconFrame: {
                                      x: artwork.x,
                                      y: artwork.y,
                                      width: artwork.width,
                                      height: artwork.height
                                    },
                                    warning: {
                                      x: warningBadge.x,
                                      y: warningBadge.y,
                                      width: warningBadge.width,
                                      height: warningBadge.height
                                    }
                                  })
  readonly property var thumbnailState: ({
                                           path: path,
                                           active: thumbnailActive,
                                           ready: previewKind === "video" && thumbnail.status === Image.Ready,
                                           imageReady: thumbnail.status === Image.Ready,
                                           playLoaded: playBadge.item !== null,
                                           warningLoaded: warningBadge.item !== null,
                                           warningName: warningBadge.item?.Accessible.name ?? "",
                                           warningDescription: warningBadge.item?.Accessible.description ?? "",
                                           unavailable: previewUnavailable,
                                           errorReason: previewError,
                                           state: thumbnail.imageState,
                                           source: String(thumbnail.source),
                                           opacity: opacity * thumbnailArtwork.opacity,
                                           reveal: thumbnailArtwork.opacity,
                                           fallbackOpacity: opacity * artwork.opacity,
                                           artworkOpacity: opacity,
                                           duration: Style.animationFast,
                                           playGeometry: {
                                             frameWidth: videoFrame.width,
                                             frameHeight: videoFrame.height,
                                             right: playBadge.x + playBadge.width,
                                             bottom: playBadge.y + playBadge.height
                                           }
                                         })
  readonly property real thumbnailWidth: thumbnail.width
  readonly property real thumbnailHeight: thumbnail.height
  Item {
    id: thumbnailArtwork
    anchors.fill: parent
    layer.enabled: true
    opacity: thumbnail.status === Image.Ready ? 1 : 0
    Behavior on opacity {
      NumberAnimation {
        duration: Style.animationFast
      }
    }
    AtmoImage {
      id: thumbnail
      anchors.fill: parent
      source: root.thumbnailActive && Paths.canDecode(root.path) && ["image", "animatedImage", "video"].includes(root.previewKind) ? root.path : ""
      active: root.thumbnailActive
      sourceRevision: String(root.modified)
      animationIntent: "still"
      fillMode: Image.PreserveAspectFit
    }
    Item {
      id: videoFrame
      anchors.centerIn: thumbnail
      width: thumbnail.paintedWidth
      height: thumbnail.paintedHeight
      visible: root.previewKind === "video" && thumbnail.status === Image.Ready
      Loader {
        id: playBadge
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        active: videoFrame.visible
        width: Math.min(root.width / 3, Style.baseWidgetSize * .55)
        height: width
        sourceComponent: Rectangle {
          radius: width / 2
          color: AtmoColor.mSurface
          AtmoIcon {
            anchors.centerIn: parent
            icon: Icon.mediaPlay
            pointSize: Math.min(Style.fontSizeS, parent.width / 2)
            color: AtmoColor.mOnSurface
          }
        }
      }
    }
  }
  FileIcon {
    id: artwork
    anchors.centerIn: parent
    width: Math.min(parent.width, parent.height)
    height: width
    opacity: 1 - thumbnailArtwork.opacity
    compact: root.compact
    descriptor: root.descriptor
  }
  Loader {
    id: warningBadge
    anchors.right: artwork.right
    anchors.bottom: artwork.bottom
    active: root.previewUnavailable
    sourceComponent: AtmoIcon {
      readonly property bool hovered: errorHover.hovered
      icon: Icon.warning
      pointSize: Math.min(Style.fontSizeM, root.width / 3)
      color: AtmoColor.mError
      Accessible.name: I18n.tr("widgets.file-picker.preview-unavailable")
      Accessible.description: root.previewError
      HoverHandler {
        id: errorHover
        parent: root
      }
    }
  }
}
