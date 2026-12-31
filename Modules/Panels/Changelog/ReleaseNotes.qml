pragma ComponentBehavior: Bound

import QtQuick
import "../../../Helpers/MarkdownBlocks.js" as MarkdownBlocks
import qs.Commons
import qs.Widgets

// Release notes of any length. Laying out text takes time in proportion to its
// length, so the notes are cut into pieces, and only the pieces in or near the
// visible part of `viewport` are laid out, one per turn of the event loop. The
// others keep an estimated height until they come near.
Column {
  id: root

  property string text: ""
  property string baseUrl: ""
  // The scroll view that these notes are somewhere in.
  property NScrollView viewport: null

  readonly property var pieces: MarkdownBlocks.split(root.text, 1200)
  readonly property int pieceCount: repeater.count
  // How many are laid out, for observers.
  property int laidOutCount: 0

  spacing: Math.max(0, twoParagraphs.implicitHeight - 2 * oneParagraph.implicitHeight)

  onPiecesChanged: {
    root.laidOutCount = 0;
    root._layoutSoon();
  }
  onViewportChanged: root._layoutSoon()
  onVisibleChanged: root._layoutSoon()
  onWidthChanged: root._layoutSoon()

  function _layoutSoon() {
    if (!layoutNext.running)
      layoutNext.start();
  }

  function _offsetOf(index) {
    let offset = 0;
    for (let i = 0; i < index; ++i)
      offset += (repeater.itemAt(i)?.height ?? 0) + root.spacing;
    return offset;
  }

  // The visible part in this item's coordinates, or null when nothing is shown.
  function _visiblePart() {
    const flickable = root.viewport?.contentItem ?? null;
    if (!flickable || !root.visible || root.width <= 0 || flickable.height <= 0)
      return null;
    const top = flickable.contentY - root.mapToItem(flickable.contentItem, 0, 0).y;
    return {
      "top": top,
      "bottom": top + flickable.height,
      "height": flickable.height
    };
  }

  // The next piece to lay out: visible ones first, then up to one view away.
  function _nextPiece() {
    const part = root._visiblePart();
    if (!part)
      return null;
    let near = null;
    let offset = 0;
    for (let i = 0; i < repeater.count; ++i) {
      const piece = repeater.itemAt(i);
      if (!piece || offset > part.bottom + part.height)
        break;
      const end = offset + piece.height;
      if (!piece.laidOut) {
        if (end > part.top && offset < part.bottom)
          return piece;
        if (!near && end > part.top - part.height)
          near = piece;
      }
      offset = end + root.spacing;
    }
    return near;
  }

  // What is visible stays where it is when a piece above it gets its real height.
  function _pieceResized(index, before, after) {
    const part = root._visiblePart();
    const end = root._offsetOf(index) + before;
    if (part && end <= part.top)
      root.viewport.shiftContent(end + root.viewport.contentItem.contentY - part.top, after - before);
  }

  Timer {
    id: layoutNext
    interval: 0
    onTriggered: {
      const piece = root._nextPiece();
      if (piece) {
        piece.laidOut = true;
        ++root.laidOutCount;
        root._layoutSoon();
      }
    }
  }

  Connections {
    target: root.viewport?.contentItem ?? null
    function onContentYChanged() {
      root._layoutSoon();
    }
    function onHeightChanged() {
      root._layoutSoon();
    }
    function onContentHeightChanged() {
      root._layoutSoon();
    }
  }

  FontMetrics {
    id: metrics
    font: oneParagraph.font
  }

  // The gap Qt leaves between two paragraphs of this text.
  component Sample: NImageText {
    visible: false
    format: "markdown"
  }
  Sample {
    id: oneParagraph
    text: "a"
  }
  Sample {
    id: twoParagraphs
    text: "a\n\na"
  }

  NText {
    visible: root.pieceCount === 0
    text: I18n.tr("changelog.panel.empty")
    color: AtmoColor.mOnSurfaceVariant
    wrapMode: Text.WordWrap
  }

  Repeater {
    id: repeater
    model: root.pieces

    Item {
      id: piece
      required property int index
      required property string modelData
      property bool laidOut: false
      property real _lastHeight: 0

      width: root.width
      height: loader.item ? loader.item.implicitHeight : MarkdownBlocks.estimatedHeight(piece.modelData, piece.width / Math.max(1, metrics.averageCharacterWidth), metrics.height, root.spacing)

      Component.onCompleted: piece._lastHeight = piece.height
      onHeightChanged: {
        const before = piece._lastHeight;
        piece._lastHeight = piece.height;
        if (before > 0)
          root._pieceResized(piece.index, before, piece.height);
      }

      Loader {
        id: loader
        width: piece.width
        active: piece.laidOut
        sourceComponent: NImageText {
          text: piece.modelData
          baseUrl: root.baseUrl
          wrapMode: Text.WordWrap
          format: "markdown"
          color: AtmoColor.mOnSurface
        }
      }
    }
  }
}
