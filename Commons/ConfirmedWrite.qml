import QtQuick
import Quickshell
import Quickshell.Io

// One write of one file, made on creation. FileView creates missing parent folders.
// It reports a failed final rename only in the log, so the file itself is read back
// before the write settles. error is empty once the file holds exactly these bytes.
Scope {
  id: root
  required property string path
  required property string bytes
  signal settled(string error)

  FileView {
    id: writer
    preload: false
    path: root.path
    printErrors: false
    onSaved: reader.path = root.path
    onSaveFailed: error => root.settled("write failed, code " + error)
  }
  FileView {
    id: reader
    printErrors: false
    onLoaded: root.settled(text() === root.bytes ? "" : "the saved file differs")
    onLoadFailed: error => root.settled("read back failed, code " + error)
  }
  Component.onCompleted: writer.setText(bytes)
}
