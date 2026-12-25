import QtQuick
import QtQuick.Pdf
import "PdfPreviewState.js" as State

// Loaded by URL only after FilePreview has successfully probed this module.
Item {
  id: root
  property url source
  readonly property string previewState: State.previewState(pdfDocument.status, page.status, {
                                                              documentReady: PdfDocument.Ready,
                                                              documentError: PdfDocument.Error,
                                                              pageReady: Image.Ready,
                                                              pageError: Image.Error
                                                            })
  PdfDocument {
    id: pdfDocument
    source: root.source
  }
  Rectangle {
    anchors.centerIn: page
    width: page.paintedWidth
    height: page.paintedHeight
    color: "white"
  }
  PdfPageImage {
    id: page
    anchors.fill: parent
    document: pdfDocument
    currentFrame: 0
    fillMode: Image.PreserveAspectFit
    asynchronous: true
  }
}
