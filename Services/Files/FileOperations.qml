import Fio as Fio
import QtQuick
import Quickshell
import Quickshell.Io
import "FileOperationState.js" as State
import qs.Commons

// The only mutation owner. Entries retain byte-exact names and confirmed
// identities; the browser owns when its current-settings projection is settled.
Scope {
  id: root
  required property var browser
  property var selection: null
  readonly property bool busy: _operation !== null || _reconcile !== null
  readonly property bool available: !_retired && !busy && browser.status === "ready"
  property bool creatingFolder: false
  property string newFolderName: ""
  property string createFolderError: ""
  readonly property bool createFolderBusy: busy && _kind === "create"
  property string renamePath: ""
  readonly property bool renaming: renamePath !== ""
  property string renameName: ""
  property string renameError: ""
  property string errorText: ""
  readonly property var pendingDelete: _pendingDelete ? _pendingDelete.paths : []
  readonly property var pendingDeleteItems: _pendingDelete ? _pendingDelete.items : []
  property var _pendingDelete: null
  property var _reconcile: null
  property var _renameNotice: null
  property var _operation: null
  property var _job: null
  property string _kind: ""
  property int _generation: 0
  property bool _retired: false
  signal folderCreated(string path)
  signal renamed(string previous, string path)
  signal renameApplied(string previous, string path)
  signal completed

  function targets() {
    if (!selection)
      return [];
    var item = browser.entry(selection.cursor);
    if (!item)
      return [];
    return selection.selectedPaths.includes(item.path) ? selection.selectedPaths.slice() : [item.path];
  }
  function context(index) {
    if (!selection || busy)
      return;
    var item = browser.entry(index);
    if (item && !selection.selectedPaths.includes(item.path))
      selection.click(index, Qt.NoModifier);
    else if (item)
      selection.moveTo(index, false, true);
    else
      selection.background(Qt.NoModifier);
  }
  function _valid(name) {
    return State.validName(name);
  }
  function _rows(paths) {
    var rows = paths.map(path => browser.entry(browser.indexOfPath(path)));
    return rows.every((row, index) => row && row.path === paths[index] && row.entry && row.entry.path.parent.uri === browser.directory.loadedPath.uri) ? rows : [];
  }
  function _start(kind, paths, extra) {
    if (!available || !browser.currentPath || !paths.length)
      return;
    var rows = kind === "create" ? [] : kind === "delete" ? null : _rows(paths);
    if (rows && kind !== "create" && rows.length !== paths.length) {
      var missing = I18n.tr("widgets.file-picker.operation-missing");
      if (kind === "rename")
        renameError = missing;
      else
        errorText = missing;
      return;
    }
    errorText = "";
    _kind = kind;
    _job = Object.assign({
                           kind: kind,
                           folder: browser.currentPath,
                           paths: paths.slice(),
                           generation: _generation
                         }, extra || {});
    if (kind === "create")
      _operation = Fio.Files.makeFolder(browser.directory.loadedPath, extra.name, root);
    else if (kind === "rename")
      _operation = Fio.Files.rename(rows[0].entry, extra.name, root);
    else if (kind === "trash")
      _operation = Fio.Files.trash(rows.map(row => row.entry), root);
    else if (kind === "inspect")
      _operation = Fio.Files.stat(rows.map(row => row.entry), root);
    else if (kind === "delete")
      _operation = Fio.Files.remove(extra.entries, {
                                      refuseMounts: true
                                    }, root);
  }
  function beginCreateFolder() {
    if (!available || !browser.currentPath)
      return;
    cancelRename();
    newFolderName = I18n.tr("widgets.file-picker.new-folder");
    createFolderError = "";
    creatingFolder = true;
  }
  function cancelCreateFolder() {
    creatingFolder = false;
    createFolderError = "";
  }
  function createFolder(name) {
    if (busy || _retired)
      return;
    newFolderName = String(name);
    creatingFolder = true;
    if (!_valid(name)) {
      createFolderError = I18n.tr("widgets.file-picker.create-folder-invalid");
      return;
    }
    _start("create", [browser.currentPath], {
             name: name
           });
  }
  function beginRename() {
    var paths = targets();
    if (!available || paths.length !== 1)
      return;
    var rows = _rows(paths);
    if (!rows.length) {
      errorText = I18n.tr("widgets.file-picker.operation-missing");
      return;
    }
    cancelCreateFolder();
    renamePath = paths[0];
    renameName = rows[0].name;
    renameError = "";
  }
  function cancelRename() {
    renamePath = "";
    renameError = "";
  }
  function rename(name) {
    if (busy || !renaming || _retired)
      return;
    renameName = String(name);
    if (!_valid(name)) {
      renameError = I18n.tr("widgets.file-picker.create-folder-invalid");
      return;
    }
    _start("rename", [renamePath], {
             name: name
           });
  }
  function trash() {
    _start("trash", targets());
  }
  function requestDelete() {
    _start("inspect", targets());
  }
  function declineDelete() {
    _pendingDelete = null;
  }
  function confirmDelete() {
    if (!_pendingDelete || busy)
      return;
    var pending = _pendingDelete;
    _pendingDelete = null;
    _start("delete", pending.paths, {
             entries: pending.entries
           });
  }
  function copyPath(background) {
    if (clipboard.running)
      return;
    var paths = background ? [browser.currentPath] : targets();
    if (!paths.length)
      return;
    clipboard.running = true;
    clipboard.write(paths.join("\n"));
    clipboard.stdinEnabled = false;
  }
  onNewFolderNameChanged: createFolderError = ""
  onRenameNameChanged: renameError = ""
  function _message(result) {
    return State.message(_kind, result, (key, values) => I18n.tr("widgets.file-picker." + key, values || {}));
  }
  function _nativeRenamed(previous, entry) {
    var job = _job;
    if (!job || (!_operation && !_reconcile) || job.kind !== "rename" || job.generation !== _generation || _retired || job.folder !== browser.currentPath || browser.pathString(previous.path) !== job.paths[0] || entry.name !== job.name)
      return;
    _prepareRename(job, entry);
    _announceRename();
  }
  function _prepareRename(job, entry) {
    if (job.renamePrepared)
      return;
    job.renamePrepared = true;
    var path = browser.pathString(entry.path);
    _renameNotice = {
      job: job,
      path: path
    };
    if (entry.name.startsWith("."))
      browser.showHidden = true;
    renameApplied(job.paths[0], path);
  }
  function _announceRename() {
    if (!_renameNotice || browser.listingOutcome === "pending")
      return;
    var notice = _renameNotice;
    _renameNotice = null;
    renamePath = "";
    if (browser.listingOutcome === "settled")
      renamed(notice.job.paths[0], notice.path);
  }
  function _finish(result) {
    var job = _job;
    if (!job || job.generation !== _generation || job.folder !== browser.currentPath || _retired)
      return;
    // Reconciliation retains busy until any showHidden/filter changes have
    // reached the rows. There is no additional disk read or chooser timer.
    _reconcile = {
      job: job,
      result: result
    };
    _operation = null;
    if (job.kind === "inspect") {
      var entries = State.confirmation(result);
      if (entries)
        _pendingDelete = {
          paths: job.paths,
          entries: entries,
          items: entries.map(entry => browser.entrySnapshot(entry))
        };
      else
      errorText = _message(State.inspectionError(result));
      _reconcile = null;
      return;
    }
    if (result.status === "done" && result.entry) {
      if (result.entry.name.startsWith("."))
        browser.showHidden = true;
      if (job.kind === "rename")
        _prepareRename(job, result.entry);
    }
    _reconciled();
  }
  function _reconciled() {
    _announceRename();
    if (!_reconcile || browser.status === "loading" || browser.listingOutcome === "pending")
      return;
    var task = _reconcile, job = task.job, result = task.result;
    _reconcile = null;
    // No rows can arrive for an ended folder. Its error owns the explanation;
    // do not announce a successful mutation into a listing that no longer exists.
    var text = _message(result);
    if (browser.listingOutcome === "ended") {
      if (text && State.toldWithoutRows(job.kind))
        errorText = text;
      return;
    }
    if (text) {
      if (job.kind === "create")
        createFolderError = text;
      else if (job.kind === "rename")
        renameError = text;
      else
        errorText = text;
    }
    if (result.status === "done" && result.entry) {
      var path = browser.pathString(result.entry.path);
      if (job.kind === "create") {
        creatingFolder = false;
        folderCreated(path);
      }
    }
    if ((result.items || []).some(item => item.status === "done") || result.status === "done")
      completed();
  }
  // Disconnect delivery, never cancel a mutation. An old folder's work keeps
  // running, but cannot alter a later visit (even a visit to the same folder).
  function _leave() {
    _generation++;
    _operation = null;
    _job = null;
    _reconcile = null;
    _renameNotice = null;
    cancelCreateFolder();
    cancelRename();
    declineDelete();
    errorText = "";
  }
  function retire() {
    _retired = true;
    _leave();
  }
  Connections {
    target: root.browser.directory
    function onEntryRenamed(previous, entry) {
      root._nativeRenamed(previous, entry);
    }
  }
  Connections {
    target: root._operation
    function onFinished(result) {
      root._finish(result);
    }
  }
  Connections {
    target: root.browser
    function onCurrentPathChanged() {
      root._leave();
    }
    function onListingOutcomeChanged() {
      // Confirmed native rename -> filter projection -> selection/cursor ->
      // queued listingChanged. No chooser hold outlives Fio's expiring hold.
      root._announceRename();
      root._reconciled();
    }
    function onStatusChanged() {
      // A new-folder load starts before currentPath changes. Its old mutation
      // can finish first, but must not clear that navigation's input or reveal
      // hidden files in the destination.
      if (root.browser.status === "loading")
        root._leave();
      root._reconciled();
    }
  }
  Process {
    id: clipboard
    command: ["timeout", "5", "wl-copy", "--type", "text/plain;charset=utf-8"]
    stdinEnabled: true
    onRunningChanged: if (!running)
                        stdinEnabled = true
    onExited: code => {
      if (code !== 0 && !root._retired)
        root.errorText = I18n.tr("widgets.file-picker.operation-clipboard");
    }
  }
}
