import Fio as Fio
import QtQml.Models
import QtQuick
import Quickshell
import "FileBrowserState.js" as State
import "FilePaths.js" as Paths
import qs.Commons

Scope {
  id: root

  Component.onCompleted: FileTypes.refreshMounts()

  readonly property string currentPath: _publication ? _publication.path : ""
  readonly property var model: _listingInitialized ? listing : null
  readonly property Fio.DirectoryModel directory: directoryModel
  readonly property bool refreshing: directoryModel.refreshing
  readonly property string listingOutcome: _listingOutcome()
  readonly property bool listingSettled: listingOutcome === "settled"
  readonly property string status: _status
  readonly property string errorText: _errorText
  property string sortKey: "name"
  property bool sortDescending: false
  property var priorityPaths: []
  readonly property var _priorityPaths: new Set(priorityPaths)
  property bool showHidden: false
  property bool foldersOnly: false
  readonly property int excludedCount: directoryModel.excludedCount
  property var nameFilter: null
  property string filterText: ""
  property string saveFilterText: ""
  readonly property bool filtering: filterText !== "" || saveFilterText !== ""
  readonly property int count: _count
  // Snapshots are values; a replaced row can keep its path, count and position.
  readonly property int listingRevision: _listingRevision
  readonly property bool canBack: _publication !== null && _publication.index > 0
  readonly property bool canForward: _publication !== null && _publication.index < _publication.history.length - 1
  readonly property bool hasHidden: directoryModel.hiddenCount > 0
  readonly property int hiddenCount: directoryModel.hiddenCount
  readonly property bool folderUnavailable: State.folderUnavailable(status, currentPath, directoryModel.refreshError.code, count, _errorOwner)
  readonly property var folderIssue: currentPath ? directoryModel.refreshError : directoryModel.error
  readonly property string unavailablePath: folderIssue.location && folderIssue.location.valid ? pathString(folderIssue.location) : currentPath
  readonly property string unavailableReason: State.folderReason(folderIssue.code)
  readonly property string recoveryPath: {
    var error = folderIssue;
    return error.nearestExisting && error.nearestExisting.valid ? pathString(error.nearestExisting) : "";
  }
  readonly property var pathParts: breadcrumbParts(currentPath, FilePlaces.home)
  readonly property var breadcrumbs: Paths.breadcrumbs(currentPath, FilePlaces.home)
  readonly property var operations: fileOperations
  readonly property bool creatingFolder: fileOperations.creatingFolder
  readonly property bool createFolderBusy: fileOperations.createFolderBusy
  readonly property string createFolderError: fileOperations.createFolderError
  property alias newFolderName: fileOperations.newFolderName
  signal folderCreated(string path)
  signal navigationRequested(string path, var context)
  signal navigationFinished(var navigation, bool ready)
  signal historyLeaving
  signal historyRestored(var state)
  signal listingChanged

  property string _status: "loading"
  property string _errorText: ""
  property string _errorOwner: ""
  property var _publication: null
  property var _navigation: null
  property bool _listingInitialized: false
  property int _listingRevision: 0
  property int _count: 0
  property bool _readingCount: false
  property bool _listingPending: false
  property string _healthError: ""
  property string _loadedRequestUri: ""

  onListingChanged: _listingRevision++

  FileCallQueue {
    id: calls
  }

  function rememberHistory(key, value) {
    if (_publication)
      _publication = State.rememberState(_publication, key, value);
  }

  function breadcrumbParts(path, home) {
    var inside = path === home || path.startsWith(home === "/" ? "/" : home + "/");
    return inside ? ["Home"].concat(path.slice(home.length).split("/").filter(part => part !== "")) : (path === "/" ? ["/"] : path.split("/").filter(part => part !== ""));
  }

  // Ordinary names stay ordinary paths. Display replacement characters require
  // a round trip: a literal U+FFFD is valid, an undecodable byte is not.
  function pathString(location) {
    return Paths.pathString(location);
  }

  function _rowsChanged() {
    // Counts describe the rows immediately, even during a navigation/error.
    // Selection and preview reconciliation still use the settled, queued edge.
    _updateCount();
    _listingPending = true;
    calls.enqueue(_flushListing);
  }

  function _updateCount() {
    // Lazy proxy sorting can emit layoutChanged from rowCount(). Do not read
    // it recursively, or from a binding that those signals would invalidate.
    if (_readingCount)
      return;
    _readingCount = true;
    try {
      _count = _listingInitialized ? listing.rowCount() : 0;
    } finally {
      _readingCount = false;
    }
  }

  // The one settings/rows barrier. Read only here if Fio changes its API name.
  // loadedPath is checked directly: its notifying stateChanged follows reset.
  function _listingOutcome() {
    var failed = directoryModel.status === Fio.DirectoryModel.Error && !directoryModel.refreshing;
    if (_listingInitialized && _publication !== null && !_navigation && failed && !directoryModel.loadedPath.valid)
      return "ended";
    // Error describes the refused requested path, not the retained loaded
    // folder. Its watched rows must keep reaching count/selection/views.
    var available = directoryModel.status === Fio.DirectoryModel.Ready || (failed && !_navigation);
    return _listingInitialized && _publication !== null && available && !directoryModel.arranging && pathString(directoryModel.loadedPath) === currentPath ? "settled" : "pending";
  }

  onListingOutcomeChanged: _sourceStateChanged()

  function _flushListing() {
    // Fio holds only the rename's two names (with its own progress expiry).
    // entryRenamed maps them before this queued edge; delete/trash never hold
    // unrelated listing changes, selection, cursor or preview reconciliation.
    if (!_listingPending || _navigation || listingOutcome === "pending")
      return;
    _listingPending = false;
    listingChanged();
  }

  FileOperations {
    id: fileOperations
    browser: root
    onFolderCreated: path => root.folderCreated(path)
  }
  function beginCreateFolder() {
    fileOperations.beginCreateFolder();
  }
  function cancelCreateFolder() {
    fileOperations.cancelCreateFolder();
  }
  function createFolder(name) {
    fileOperations.createFolder(name);
  }

  // A replaced navigation never finishes. Completion is queued even for an
  // immediately refused path, so callers can first retain the returned object.
  function navigate(path, context) {
    navigationRequested(path, context);
    var target = State.navigationPath(path, FilePlaces.home);
    if (target === null || !Fio.Files.location(target).valid) {
      _navigation = null;
      directoryModel.path = directoryModel.loadedPath.valid ? directoryModel.loadedPath : "";
      _report("navigation", I18n.tr("widgets.file-picker.absolute-folder"));
      return null;
    }
    _errorText = "";
    _errorOwner = "";
    return _begin(target, -1);
  }

  function _navigateHistory(index) {
    var path = _publication.history[index].path;
    navigationRequested(path, null);
    _errorText = "";
    _errorOwner = "";
    _begin(path, index);
  }

  function _begin(target, historyIndex) {
    var location = Fio.Files.location(target);
    // Fio rereads loadedPath for both the displayed physical path and the
    // original request (which can contain link/..). Keep both identities.
    var rereading = directoryModel.loadedPath.valid && (location.uri === directoryModel.loadedPath.uri || location.uri === _loadedRequestUri);
    var navigation = {
      target: target,
      historyIndex: historyIndex,
      path: currentPath,
      restore: null,
      published: rereading,
      refresh: rereading
    };
    _navigation = navigation;
    _status = navigation.refresh ? "ready" : "loading";
    // Setting the requested path back to loadedPath both restores Ready and
    // starts the re-read. Calling refresh() as well would request a second scan.
    if (Fio.Files.location(directoryModel.path).uri !== location.uri)
      directoryModel.path = target;
    else
      directoryModel.refresh();
    _sourceStateChanged();
    return navigation;
  }

  function _report(owner, text) {
    _errorOwner = owner;
    _errorText = text;
    _status = "error";
  }

  function _reportFolder(owner, path, code) {
    path = path.replace(/\/+$/, "") || "/";
    _report(owner, I18n.tr("widgets.file-picker.open-folder-error", {
                             path: Paths.leaf(path) || "/",
                             reason: I18n.tr("widgets.file-picker.folder-reason-" + State.folderReason(code))
                           }));
  }

  function _leaving() {
    if (_publication)
      historyLeaving();
  }

  // Use the proxy's reset, not a binding to loadedPath's later stateChanged.
  // Its mapping is now rebuilt, and Fio has already installed the new path.
  function _publish() {
    var navigation = _navigation;
    if (!navigation || !directoryModel.loadedPath.valid)
      return;
    navigation.path = pathString(directoryModel.loadedPath);
    var next = State.publish(_publication, navigation);
    navigation.restore = next.restore;
    navigation.published = true;
    _loadedRequestUri = Fio.Files.location(directoryModel.path).uri;
    _updateCount();
    _publication = next.publication;
    FileTypes.refreshMounts();
  }

  function _complete(navigation, ready, error) {
    if (navigation !== _navigation || (ready && !listingSettled))
      return;
    _navigation = null;
    if (ready)
      _status = "ready";
    else
      _reportFolder(navigation.refresh ? "health" : "navigation", error.location && error.location.valid ? pathString(error.location) : navigation.target, error.code);
    _flushListing();
    if (ready && navigation.restore !== null)
      historyRestored(navigation.restore);
    navigationFinished(navigation, ready);
  }

  function _sourceStateChanged() {
    calls.enqueue(_settleState);
  }

  function _settleState() {
    // Error and refreshError may still describe the previous read. In
    // particular, a retry can be queued behind a refresh of the shown folder.
    if (directoryModel.refreshing)
      return;
    var navigation = _navigation;
    if (navigation) {
      if (directoryModel.status === Fio.DirectoryModel.Error)
        _complete(navigation, false, directoryModel.error);
      else if (navigation.refresh && directoryModel.stale)
        _complete(navigation, false, directoryModel.refreshError);
      else if (directoryModel.status === Fio.DirectoryModel.Ready && !directoryModel.arranging) {
        // A first-time spelling such as child/.. can finish without resetting
        // the rows. Ready is the requested read's outcome; loadedPath tells us
        // whether it is the folder already published, without rewriting "..".
        if (!navigation.published && pathString(directoryModel.loadedPath) === currentPath) {
          _publish();
          _rowsChanged();
        }
        if (navigation.published && listingSettled)
          _complete(navigation, true, null);
      }
    }
    // A refresh of the old folder must not interfere with a new navigation.
    if (_navigation || directoryModel.status === Fio.DirectoryModel.Loading)
      return;
    var error = directoryModel.refreshError;
    var nearest = error.nearestExisting && error.nearestExisting.valid ? pathString(error.nearestExisting) : "";
    var action = State.healthAction(error.code, nearest, currentPath, _errorOwner === "health");
    if (action === "leave") {
      var key = error.code + ":" + currentPath;
      if (_healthError === key)
        return;
      _healthError = key;
      // Like the former parent fallback, keep the explanation after moving.
      _reportFolder("recovery", currentPath, error.code);
      _begin(nearest, -1);
    } else if (action === "report") {
      if (_errorOwner !== "navigation")
        _reportFolder("health", currentPath, error.code);
    } else {
      _healthError = "";
      if (action === "recover" && listingSettled) {
        _errorText = "";
        _errorOwner = "";
        _status = "ready";
      }
    }
    _flushListing();
  }

  function _refreshed() {
    _rowsChanged();
    _sourceStateChanged();
  }

  function back() {
    if (canBack)
      _navigateHistory(_publication.index - 1);
  }
  function forward() {
    if (canForward)
      _navigateHistory(_publication.index + 1);
  }
  function parentPath(path) {
    return Paths.parent(path);
  }
  function up() {
    navigate(parentPath(currentPath));
  }
  function refresh() {
    // Another folder on its way in is already a fresh read.
    if (!_navigation || _navigation.refresh)
      return navigate(currentPath);
    return null;
  }

  function entryCount() {
    return _count;
  }
  function entrySnapshot(entry) {
    return {
      name: entry.name,
      path: pathString(entry.path),
      directory: entry.isFolder,
      size: entry.size,
      modified: entry.modified,
      entry: entry
    };
  }
  function entry(index) {
    if (index < 0 || index >= entryCount())
      return null;
    var row = directoryModel.get(listing.mapToSource(listing.index(index, 0)).row);
    return entrySnapshot(row.entry);
  }
  function indexOfPath(path) {
    var row = directoryModel.indexOf(path);
    return row < 0 || !_listingInitialized || !_publication ? -1 : listing.mapFromSource(directoryModel.index(row, 0)).row;
  }

  Fio.DirectoryModel {
    id: directoryModel
    showHidden: root.showHidden
    foldersOnly: root.foldersOnly
    queries: [root.filterText, root.saveFilterText]
    typeFilter: State.typeFilter(root.nameFilter)
    sortBy: root.sortKey === "size" ? Fio.DirectoryModel.Size : root.sortKey === "type" ? Fio.DirectoryModel.Type : root.sortKey === "modified" ? Fio.DirectoryModel.Modified : Fio.DirectoryModel.Name
    descending: root.sortDescending
    onModelAboutToBeReset: root._leaving()
    onStateChanged: root._sourceStateChanged()
    onRefreshed: root._refreshed()
    // The proxy can be silent for a filtered row's change.
    onDataChanged: root._rowsChanged()
  }

  on_PriorityPathsChanged: listing.invalidateSorter()

  SortFilterProxyModel {
    id: listing
    model: directoryModel
    Component.onCompleted: {
      root._listingInitialized = true;
      root._rowsChanged();
    }
    filters: [
      ValueFilter {
        roleName: "isBroken"
        value: false
      },
      ValueFilter {
        roleName: "kind"
        value: "other"
        inverted: true
      },
      ValueFilter {
        roleName: "targetKind"
        value: "other"
        inverted: true
      }
    ]
    // Qt's sorter compositor uses source-row order for ties, including new
    // rows and layouts. Fio owns every within-group comparison.
    sorters: FunctionSorter {
      enabled: root._priorityPaths.size > 0
      function compare(lhs: PathRole, rhs: PathRole): int {
        return Paths.comparePriorityPaths(root._priorityPaths, root.pathString(lhs.path), root.pathString(rhs.path));
      }
    }
    onModelReset: {
      // Store the new count before publishing the new path. A
      // currentPathChanged consumer must not read the previous folder's count.
      root._rowsChanged();
      root._publish();
    }
    onRowsInserted: root._rowsChanged()
    onRowsRemoved: root._rowsChanged()
    onLayoutChanged: root._rowsChanged()
    onDataChanged: root._rowsChanged()
  }
  component PathRole: QtObject {
    property var path
  }
}
