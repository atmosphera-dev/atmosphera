pragma ComponentBehavior: Bound

import QtMultimedia
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../Services/Files/FilePaths.js" as Paths
import "FilePreviewLayout.js" as PreviewLayout
import qs.Commons
import qs.Services.Files
import qs.Widgets

FocusScope {
  id: root
  property var tooltipApi: null
  required property var preview
  property bool opened: false
  property Item keyFocusOwner: null
  property int cursor: -1
  property int count: 0
  property bool _returnFocus: true
  readonly property var neighbors: PreviewLayout.neighbors(cursor, count)
  NInputGuard {
    target: root
    focusOwner: root._returnFocus ? root.keyFocusOwner : null
    focusOnActivation: true
  }
  property rect origin: Qt.rect(0, 0, 1, 1)
  readonly property var item: preview.item
  readonly property string sourceUrl: preview.path ? Paths.uri(preview.path).uri : ""
  readonly property bool decodable: Paths.canDecode(preview.path)
  readonly property var renderer: mediaLoader.item
  readonly property var playback: mediaPlayback
  readonly property var playbackState: playback.snapshot
  function transportGeometry() {
    return transport.item ? transport.item.controlGeometry() : [];
  }
  readonly property bool expanding: grow.running
  readonly property bool audio: decodable && preview.kind === "audio"
  readonly property bool media: decodable && (audio || preview.kind === "video")
  readonly property size targetSize: Qt.size(Math.max(1, width), Math.max(1, height))
  readonly property rect geometry: Qt.rect(sheet.x, sheet.y, sheet.width, sheet.height)
  readonly property real targetX: 0
  readonly property real targetY: 0
  readonly property string details: PreviewLayout.details(item, PreviewLayout.typeLabel(item, FileTypes.extension, I18n.tr), renderer && renderer.dimensions !== undefined ? renderer.dimensions : null, FileTypes.formatSize, FileTypes.formatDate)
  signal closeRequested
  signal moveRequested(int delta)
  visible: opened
  clip: true
  Accessible.role: Accessible.Pane
  Accessible.name: root.item ? root.item.name : I18n.tr("widgets.file-picker.title")

  FilePlayback {
    id: mediaPlayback
    active: root.opened && root.media
    looping: root.preview.kind === "video"
    source: root.decodable ? root.sourceUrl : ""
    // While the kind changes, the view for the old one is still there and has no output.
    videoOutput: root.preview.kind === "video" ? mediaLoader.item?.videoOutput ?? null : null
  }
  NScopedShortcut {
    scope: root
    sequence: "Space"
    enabled: root.opened && root.activeFocus
    onActivated: root.closeRequested()
  }
  NScopedShortcut {
    scope: root
    sequence: "Left"
    enabled: root.opened && root.activeFocus && (!transport.item || !transport.item.adjusting)
    onActivated: root.moveRequested(-1)
  }
  NScopedShortcut {
    scope: root
    sequence: "Right"
    enabled: root.opened && root.activeFocus && (!transport.item || !transport.item.adjusting)
    onActivated: root.moveRequested(1)
  }
  NScopedShortcut {
    scope: root
    sequence: "Up"
    enabled: root.opened && root.activeFocus && (!transport.item || !transport.item.adjusting)
    onActivated: root.moveRequested(-1)
  }
  NScopedShortcut {
    scope: root
    sequence: "Down"
    enabled: root.opened && root.activeFocus && (!transport.item || !transport.item.adjusting)
    onActivated: root.moveRequested(1)
  }
  NScopedShortcut {
    scope: root
    sequence: "Ctrl+P"
    enabled: root.opened && root.activeFocus && root.media
    onActivated: playback.toggle()
  }
  NScopedShortcut {
    scope: root
    sequence: "Ctrl+Left"
    enabled: root.opened && root.activeFocus && root.media
    onActivated: playback.seekBy(-5000)
  }
  NScopedShortcut {
    scope: root
    sequence: "Ctrl+Right"
    enabled: root.opened && root.activeFocus && root.media
    onActivated: playback.seekBy(5000)
  }
  NScopedShortcut {
    scope: root
    sequence: "Ctrl+Up"
    enabled: root.opened && root.activeFocus && root.media
    onActivated: playback.volumeBy(0.05)
  }
  NScopedShortcut {
    scope: root
    sequence: "Ctrl+Down"
    enabled: root.opened && root.activeFocus && root.media
    onActivated: playback.volumeBy(-0.05)
  }

  function openFrom(tile) {
    _returnFocus = true;
    origin = tile;
    opened = true;
    forceActiveFocus();
    grow.restart();
  }
  function close(restoreFocus) {
    _returnFocus = restoreFocus;
    grow.stop();
    opened = false;
  }
  // The listing says which row it has now; this view's own item follows later.
  function updateContext(reason, current = item) {
    if (opened && PreviewLayout.closesFor(reason, current))
      close(PreviewLayout.returnsFocus(reason));
  }
  function snapshot(target) {
    function rect(item) {
      var r = item.mapToItem(target, 0, 0, item.width, item.height);
      return {
        x: r.x,
        y: r.y,
        width: r.width,
        height: r.height
      };
    }
    return {
      frame: rect(root),
      details: details,
      detailsFrame: rect(detailsRow),
      nameFrame: rect(fileName),
      factsFrame: rect(fileFacts),
      nameTruncated: fileName.truncated,
      nameNaturalWidth: fileName.implicitWidth,
      mediaFrame: rect(mediaLoader),
      transportFrame: transport.active ? rect(transport) : null,
      previous: previousButton.visible,
      next: nextButton.visible,
      controls: [previousButton, nextButton, backButton].filter(button => button.visible).map(button => Object.assign({
                                                                                                                        name: button.Accessible.name
                                                                                                                      }, rect(button)))
    };
  }
  Keys.onPressed: event => {
    if (event.modifiers !== Qt.NoModifier) {
      event.accepted = false;
      return;
    }
    event.accepted = true;
    if (event.key === Qt.Key_Space || event.key === Qt.Key_Escape)
      closeRequested();
    else if ([Qt.Key_Left, Qt.Key_Up].includes(event.key))
      moveRequested(-1);
    else if ([Qt.Key_Right, Qt.Key_Down].includes(event.key))
      moveRequested(1);
    else
      event.accepted = false;
  }
  Rectangle {
    id: sheet
    x: root.targetX
    y: root.targetY
    width: root.targetSize.width
    height: root.targetSize.height
    color: AtmoColor.mSurface
    MouseArea {
      anchors.fill: parent
    }
    ParallelAnimation {
      id: grow
      NumberAnimation {
        target: sheet
        property: "x"
        from: root.origin.x
        to: root.targetX
        duration: Style.animationNormal
        easing.type: Easing.OutCubic
      }
      NumberAnimation {
        target: sheet
        property: "y"
        from: root.origin.y
        to: root.targetY
        duration: Style.animationNormal
        easing.type: Easing.OutCubic
      }
      NumberAnimation {
        target: sheet
        property: "width"
        from: root.origin.width
        to: root.targetSize.width
        duration: Style.animationNormal
        easing.type: Easing.OutCubic
      }
      NumberAnimation {
        target: sheet
        property: "height"
        from: root.origin.height
        to: root.targetSize.height
        duration: Style.animationNormal
        easing.type: Easing.OutCubic
      }
    }
    ColumnLayout {
      id: sheetContent
      anchors.fill: parent
      anchors.margins: Style.marginL
      spacing: Style.marginM
      RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: Style.marginM
        Item {
          Layout.preferredWidth: previousButton.implicitHeight
          Layout.fillHeight: true
          anchors.alignWhenCentered: false
          ChooserButton {
            id: previousButton
            anchors.centerIn: parent
            anchors.alignWhenCentered: false
            tooltipApi: root.tooltipApi
            icon: Icon.chevronLeft
            tooltipText: I18n.tr("common.previous")
            visible: root.neighbors.previous
            onClicked: root.moveRequested(-1)
          }
        }
        Loader {
          id: mediaLoader
          Layout.fillWidth: true
          Layout.fillHeight: true
          active: root.opened
          sourceComponent: root.preview.status === "error" || (!root.decodable && root.preview.kind !== "text") ? information : ({
                                                                                                                                   image: imagePreview,
                                                                                                                                   animatedImage: imagePreview,
                                                                                                                                   video: movingImage,
                                                                                                                                   audio: sound,
                                                                                                                                   text: textPreview,
                                                                                                                                   pdf: root.preview.pdfAvailable ? pdfPreview : information
                                                                                                                                 })[root.preview.kind] || information
        }
        Item {
          Layout.preferredWidth: nextButton.implicitHeight
          Layout.fillHeight: true
          anchors.alignWhenCentered: false
          ChooserButton {
            id: nextButton
            anchors.centerIn: parent
            anchors.alignWhenCentered: false
            tooltipApi: root.tooltipApi
            icon: Icon.chevronRight
            tooltipText: I18n.tr("common.next")
            visible: root.neighbors.next
            onClicked: root.moveRequested(1)
          }
        }
      }
      Loader {
        id: transport
        Layout.fillWidth: true
        active: root.opened && root.media
        visible: active
        sourceComponent: FileMediaControls {
          tooltipApi: root.tooltipApi
          playback: mediaPlayback
        }
      }
      RowLayout {
        id: detailsRow
        Layout.fillWidth: true
        spacing: Style.marginM
        NText {
          id: fileName
          Layout.minimumWidth: 0
          Layout.fillWidth: true
          Layout.preferredWidth: Math.ceil(implicitWidth)
          Layout.maximumWidth: Math.ceil(implicitWidth)
          text: root.item ? root.item.name : ""
          elide: Text.ElideMiddle
          font.weight: Style.fontWeightSemiBold
          Accessible.name: text
        }
        NText {
          id: fileFacts
          Layout.minimumWidth: 0
          Layout.fillWidth: true
          Layout.preferredWidth: implicitWidth
          text: root.details
          pointSize: Style.fontSizeS
          features: ({
                       tnum: 1
                     })
          color: AtmoColor.mOnSurfaceVariant
        }
        ChooserButton {
          id: backButton
          text: I18n.tr("widgets.file-picker.back-to-list")
          onClicked: root.closeRequested()
        }
      }
    }
  }
  Component {
    id: imagePreview
    Item {
      readonly property string previewState: image.status === Image.Ready ? "ready" : image.status === Image.Error ? "error" : "loading"
      readonly property bool playing: image.playing
      readonly property int frames: image.frameCount
      readonly property string errorReason: image.errorReason
      readonly property size dimensions: image.decodedSize
      AtmoImage {
        id: image
        anchors.fill: parent
        source: root.sourceUrl
        fillMode: Image.PreserveAspectFit
        asynchronous: true
        animationIntent: "preserve"
        sourceRevision: root.item ? String(root.item.modified) : ""
        playing: root.opened && Style.animationNormal > 0
      }
      NText {
        anchors.centerIn: parent
        visible: image.status === Image.Error
        text: I18n.tr("widgets.file-picker.preview-unavailable") + ": " + image.errorReason
        width: Math.min(implicitWidth, parent.width)
        elide: Text.ElideRight
        Accessible.description: image.errorReason
      }
    }
  }
  Component {
    id: movingImage
    Item {
      readonly property string previewState: playback.status === "error" ? "error" : video.sourceRect.width > 0 ? "ready" : "loading"
      readonly property real position: playback.position
      readonly property var videoOutput: video
      readonly property size dimensions: Qt.size(video.sourceRect.width, video.sourceRect.height)
      VideoOutput {
        id: video
        anchors.fill: parent
        fillMode: VideoOutput.PreserveAspectFit
      }
      NText {
        anchors.centerIn: parent
        visible: playback.status === "error"
        text: I18n.tr("widgets.file-picker.preview-unavailable")
      }
    }
  }
  Component {
    id: sound
    RowLayout {
      readonly property string previewState: playback.status
      readonly property real position: playback.position
      spacing: Style.marginL
      AtmoIcon {
        icon: Icon.filepickerMusic
        pointSize: Style.fontSizeXXXL * 2
        color: AtmoColor.mOnSurfaceVariant
      }
      ColumnLayout {
        Layout.fillWidth: true
        spacing: Style.marginXS
        NText {
          Layout.fillWidth: true
          visible: text !== ""
          text: playback.title !== (root.item ? root.item.name : "") ? playback.title : ""
          pointSize: Style.fontSizeM
        }
        NText {
          Layout.fillWidth: true
          visible: text !== ""
          text: playback.artist
          pointSize: Style.fontSizeM
        }
        NText {
          Layout.fillWidth: true
          visible: text !== ""
          text: playback.album
          pointSize: Style.fontSizeS
          color: AtmoColor.mOnSurfaceVariant
        }
        NText {
          Layout.fillWidth: true
          visible: playback.status === "error"
          text: I18n.tr("widgets.file-picker.preview-unavailable")
          color: AtmoColor.mError
        }
      }
    }
  }
  Component {
    id: textPreview
    ColumnLayout {
      readonly property string previewState: root.preview.status
      spacing: Style.marginM
      NText {
        id: textTypography
        visible: false
        pointSize: Style.fontSizeM
      }
      ScrollView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        TextArea {
          readOnly: true
          selectByMouse: true
          text: root.preview.text
          textFormat: TextEdit.PlainText
          wrapMode: TextEdit.Wrap
          font: textTypography.font
          color: AtmoColor.mOnSurface
          background: null
        }
      }
      NText {
        visible: root.preview.truncated
        text: I18n.tr("widgets.file-picker.preview-truncated")
        pointSize: Style.fontSizeS
        color: AtmoColor.mOnSurfaceVariant
      }
    }
  }
  Component {
    id: pdfPreview
    Item {
      readonly property bool unavailable: pdf.status === Loader.Error || (!!pdf.item && pdf.item.previewState === "error")
      readonly property string previewState: unavailable ? "info" : pdf.item ? pdf.item.previewState : "loading"
      Loader {
        id: pdf
        anchors.fill: parent
        source: root.preview.pdfAvailable ? Qt.resolvedUrl("Optional/PdfQuickLook.qml") : ""
        onLoaded: item.source = Qt.binding(() => root.sourceUrl)
      }
      Loader {
        anchors.fill: parent
        active: parent.unavailable
        sourceComponent: information
      }
    }
  }
  Component {
    id: information
    ColumnLayout {
      readonly property string previewState: "info"
      Item {
        Layout.fillHeight: true
      }
      AtmoIcon {
        Layout.alignment: Qt.AlignHCenter
        icon: root.item ? FileTypes.icon(root.item.name, root.item.directory) : Icon.filepickerFile
        pointSize: Style.fontSizeXXXL * 3
        color: AtmoColor.mOnSurfaceVariant
      }
      NText {
        Layout.alignment: Qt.AlignHCenter
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        text: root.item ? root.item.name : ""
        pointSize: Style.fontSizeL
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideMiddle
      }
      NText {
        Layout.alignment: Qt.AlignHCenter
        text: root.preview.errorText || I18n.tr("widgets.file-picker.file-information")
        pointSize: Style.fontSizeS
        color: AtmoColor.mOnSurfaceVariant
      }
      Item {
        Layout.fillHeight: true
      }
    }
  }
}
