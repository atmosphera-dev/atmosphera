pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import "FileChooserMemoryData.js" as Data
import qs.Commons

Singleton {
  id: root

  readonly property bool ready: _ready
  readonly property var recentLocations: _recentLocations
  readonly property var recentEntries: _recentLocations.map(path => ({
    path: path,
    lastUsed: _data.recentTimes[path] || 0
  }))
  readonly property var preferences: _data.preferences
  readonly property string home: Quickshell.env("HOME") || "/"
  readonly property bool savePending: _unsaved !== ""
  readonly property string saveError: _saveError
  property bool _ready: false
  // The only authority after the first load. The file is written from it and
  // never read back into it, so an older write cannot replace a newer choice.
  property var _data: Data.admit("")
  property bool _admitted: false
  property var _recentLocations: []
  property var _validPaths: []
  property int _generation: 0
  property string _unsaved: ""
  property var _saving: null
  property string _saveError: ""
  signal refreshed

  // Merely opening a request never creates or rewrites this file.
  FileView {
    id: view
    path: Settings.cacheDir + "filechooser.json"
    printErrors: false
    onLoaded: root._admit(text())
    onLoadFailed: root._admit("")
  }

  function _admit(text) {
    if (_admitted)
      return;
    _admitted = true;
    _data = Data.admit(text);
    refresh();
  }

  readonly property string _validateCode: `
import json, os, sys
paths = json.loads(sys.argv[1])
print(json.dumps([p for p in paths if isinstance(p, str) and os.path.isabs(p) and os.path.isdir(p) and os.access(p, os.R_OK | os.X_OK)]))
`

  function refresh() {
    // The first load refreshes once there is something to validate.
    if (!_admitted)
      return;
    var generation = ++_generation;
    var paths = Data.candidates(_data);
    OwnedProcess.run(root, ["timeout", "5", "python3", "-c", _validateCode, JSON.stringify(paths)], null, result => root._validated(generation, Data.validated(result, paths)));
  }

  function _validated(generation, valid) {
    if (generation !== _generation)
      return;
    if (valid === null)
      Logger.w("FileChooserMemory", "Could not validate remembered folders");
    _validPaths = valid || [];
    _recentLocations = _data.recent.filter(path => _validPaths.includes(path));
    _ready = true;
    refreshed();
  }

  function folderFor(appId) {
    var path = appId ? _data.appFolders[appId] : "";
    if (path && _validPaths.includes(path))
      return path;
    return _validPaths.includes(_data.sharedFolder) ? _data.sharedFolder : home;
  }

  function remember(appId, folder, prefs) {
    if (!Data.isFolderPath(folder))
      return;
    // The successful request has just validated this directory. Publish one
    // immutable snapshot, and filter old/missing entries on each refresh.
    _admitted = true;
    _data = Data.remember(_data, _validPaths, appId, folder, prefs, Date.now());
    _validPaths = _validPaths.concat([folder]);
    _recentLocations = _data.recent.filter(path => _validPaths.includes(path));
    refresh();
    _unsaved = Data.serialize(_data);
    retrySave();
  }

  // One write at a time, always of the newest accepted state. A failed write
  // keeps that state for the next accepted request or an explicit retry.
  function retrySave() {
    if (!_saving && _unsaved)
      _saving = saveFactory.createObject(root, {
                                           bytes: _unsaved
                                         });
  }

  function _saved(save, error) {
    if (save !== _saving)
      return;
    var superseded = save.bytes !== _unsaved;
    _saving = null;
    save.destroy();
    _saveError = error;
    if (error)
      Logger.w("FileChooserMemory", "Could not save chooser memory:", error);
    if (superseded)
      retrySave();
    else if (!error)
      _unsaved = "";
  }

  // FileView creates missing parent folders. It reports a failed final rename
  // only in the log, so the file itself is read back before this write settles.
  Component {
    id: saveFactory
    Scope {
      id: save
      required property string bytes
      FileView {
        id: writer
        preload: false
        path: view.path
        printErrors: false
        onSaved: reader.path = view.path
        onSaveFailed: error => root._saved(save, "write failed, code " + error)
      }
      FileView {
        id: reader
        printErrors: false
        onLoaded: root._saved(save, text() === save.bytes ? "" : "the saved file differs")
        onLoadFailed: error => root._saved(save, "read back failed, code " + error)
      }
      Component.onCompleted: writer.setText(bytes)
    }
  }
}
