import QtQuick
import Quickshell
import qs.Commons

// Browse and activate files; never open a portal request or settle a selection.
Scope {
  id: root
  property string startPath
  property string filterText
  property string mimeType
  property alias priorityPaths: files.priorityPaths
  property alias viewMode: view.mode
  readonly property FileViewSettings viewSettings: view
  readonly property FileBrowser browser: files
  readonly property FileSelection selection: cursor
  readonly property bool settled: false
  readonly property string errorText: _pathError || files.errorText
  property string _pathError: ""
  signal fileActivated(string path)
  signal locationAccepted

  FileCallQueue {
    id: calls
  }

  function start() {
    files.navigate(startPath);
  }

  function activate(index) {
    if (files.status !== "ready")
      return;
    const entry = files.entry(index);
    if (!entry)
      return;
    if (entry.directory)
      files.navigate(entry.path);
    else
      fileActivated(entry.path);
  }

  function submitPath(text, source) {
    _pathError = "";
    location.resolve(text, source);
  }

  function acceptLocation(result) {
    if (result.action !== "navigate") {
      _pathError = I18n.tr("widgets.file-picker.wrong-kind");
      return;
    }
    files.navigate(result.paths[0]);
    locationAccepted();
  }

  function resetLocation() {
    location.invalidate();
    _pathError = "";
  }

  onStartPathChanged: calls.enqueue(start)
  Component.onCompleted: calls.enqueue(start)

  FileViewSettings {
    id: view
  }
  FileBrowser {
    id: files
    filterText: root.filterText
    nameFilter: root.mimeType ? ["", [[1, root.mimeType]]] : null
    onNavigationRequested: root.resetLocation()
  }
  FileSelection {
    id: cursor
    browser: files
  }
  FilePathResolver {
    id: location
    basePath: files.currentPath || root.startPath
    onFailed: reason => root._pathError = I18n.tr("widgets.file-picker." + reason)
    onResolved: result => root.acceptLocation(result)
  }
}
