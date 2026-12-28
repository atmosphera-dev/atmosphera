import Qt.labs.folderlistmodel
import QtQml.Models
import QtQuick
import Quickshell
import "../../Helpers/PortalPaths.js" as PortalPaths
import "FileBrowserState.js" as State
import "FilePaths.js" as Paths
import qs.Commons

Scope {
  id: root

  Component.onCompleted: FileTypes.refreshMounts()

  readonly property string currentPath: _publication ? _publication.path : ""
  readonly property var model: _listingInitialized ? listing : null
  readonly property string status: _status
  readonly property string errorText: _errorText
  property string sortKey: "name"
  property bool sortDescending: false
  property var priorityPaths: []
  readonly property var _priorityPaths: new Set(priorityPaths)
  property bool showHidden: false
  property var nameFilter: null
  property string filterText: ""
  property string saveFilterText: ""
  readonly property bool filtering: filterText !== "" || saveFilterText !== ""
  readonly property int count: {
    void _listingRevision;
    return entryCount();
  }
  // Entry snapshots are plain values: read this to notice a replaced row whose
  // count, path and position all stayed the same.
  readonly property int listingRevision: _listingRevision
  readonly property bool canBack: _publication !== null && _publication.index > 0
  readonly property bool canForward: _publication !== null && _publication.index < _publication.history.length - 1
  readonly property bool hasHidden: _publication !== null && _publication.hidden
  readonly property var pathParts: breadcrumbParts(currentPath, FilePlaces.home)
  readonly property var breadcrumbs: Paths.breadcrumbs(currentPath, FilePlaces.home)
  readonly property var operations: fileOperations
  readonly property bool creatingFolder: fileOperations.creatingFolder
  readonly property bool createFolderBusy: fileOperations.createFolderBusy
  readonly property string createFolderError: fileOperations.createFolderError
  property alias newFolderName: fileOperations.newFolderName
  signal folderCreated(string path)
  // context is whatever the caller of navigate() passed, so that caller can
  // tell its own navigation from any other.
  signal navigationRequested(string path, var context)
  signal navigationFinished(var navigation, bool ready)
  signal historyLeaving
  signal historyRestored(var state)
  function rememberHistory(key, value) {
    if (_publication)
      _publication = State.rememberState(_publication, key, value);
  }

  function breadcrumbParts(path, home) {
    var inside = path === home || path.startsWith(home === "/" ? "/" : home + "/");
    return inside ? ["Home"].concat(path.slice(home.length).split("/").filter(part => part !== "")) : (path === "/" ? ["/"] : path.split("/").filter(part => part !== ""));
  }

  property string _status: "loading"
  property string _errorText: ""
  // Which owner reported the current error: "navigation" or "health".
  property string _errorOwner: ""
  // The folder on screen: path, model, hidden flag and history change together.
  property var _publication: null
  // Typed, so history and hidden updates never look like a new model.
  readonly property FolderListModel _source: _publication ? _publication.source : null
  // The one replacement being checked and loaded. Every later stage belongs to
  // this exact object, so a superseded stage has nothing to apply to.
  property var _navigation: null
  // The one running check of the published folder.
  property var _health: null
  property bool _healthAgain: false
  property bool _listingInitialized: false
  property int _listingRevision: 0
  property int _pathIndexRevision: -1
  property var _pathIndices: ({})

  // The published model is between removing its rows and listing them again.
  // That empty moment is not a listing: it would drop the selection.
  property bool _relisting: false

  signal listingChanged
  onListingChanged: _listingRevision++
  function _rowsChanged() {
    if (!_relisting)
      listingChanged();
  }
  FileOperations {
    id: fileOperations
    browser: root
    onFolderCreated: path => root.folderCreated(path)
  }
  // Compatibility surface for existing callers; state/mutations have one owner.
  function beginCreateFolder() {
    fileOperations.beginCreateFolder();
  }
  function cancelCreateFolder() {
    fileOperations.cancelCreateFolder();
  }
  function createFolder(name) {
    fileOperations.createFolder(name);
  }

  // All filesystem reads are bounded, argument-vector calls. A failed target
  // never reaches FolderListModel, so it cannot disconnect folder from listing.
  readonly property string _checkCode: `
import errno, json, os, sys
p = os.path.expanduser(sys.argv[1])
try:
    with os.scandir(p) as entries:
        if not os.access(p, os.R_OK | os.X_OK):
            raise PermissionError(13, os.strerror(13), p)
        hidden = any(e.name.startswith('.') for e in entries)
    p = os.path.realpath(p, strict=True) if '..' in p.split('/') else os.path.abspath(p)
    print(json.dumps({'ok': True, 'path': p, 'hidden': hidden}))
except OSError as e:
    parent = p
    while not os.path.isdir(parent) and parent != '/':
        parent = os.path.dirname(parent)
    reason = {errno.ENOENT: 'missing', errno.EACCES: 'permission', errno.EPERM: 'permission', errno.ENOTDIR: 'not-folder', errno.ELOOP: 'link-loop', errno.ENAMETOOLONG: 'name-too-long'}.get(e.errno, 'unavailable')
    print(json.dumps({'ok': False, 'reason': reason, 'path': p, 'parent': parent, 'missing': e.errno == errno.ENOENT}))
`

  FileWorker {
    id: navigationCheck
  }
  FileWorker {
    id: healthCheck
  }

  function _inspectFolder(worker, path, complete) {
    worker.run(["-c", _checkCode, path], result => complete(State.checkAnswer(result)));
  }

  // Returns the navigation that navigationFinished reports, or null when the
  // path is refused. A navigation that is replaced never finishes.
  function navigate(path, context) {
    navigationRequested(path, context);
    if (typeof path !== "string" || path.indexOf("\u0000") >= 0 || !(path[0] === "/" || path === "~" || path.startsWith("~/"))) {
      _retire();
      _report("navigation", I18n.tr("widgets.file-picker.absolute-folder"));
      return null;
    }
    _errorText = "";
    return _begin(path, -1, false);
  }

  function _navigateHistory(index) {
    var path = _publication.history[index].path;
    navigationRequested(path, null);
    _begin(path, index, false);
  }

  // Ends the authority of whatever was pending, for a replacement or an error.
  function _retire() {
    var source = _navigation ? _navigation.source : null;
    _navigation = null;
    _health = null;
    _healthAgain = false;
    navigationCheck.stop();
    healthCheck.stop();
    if (source && source !== _source)
      source.destroy();
  }

  function _begin(target, historyIndex, recovering) {
    _retire();
    var navigation = {
      target: target,
      historyIndex: historyIndex,
      recovering: recovering,
      path: "",
      hidden: false,
      source: null,
      restore: null
    };
    _navigation = navigation;
    _status = "loading";
    _inspectFolder(navigationCheck, target, answer => root._admit(navigation, answer));
    return navigation;
  }

  function _admit(navigation, answer) {
    if (navigation !== _navigation)
      return;
    if (!answer.ok) {
      _reject(navigation, answer.path || navigation.target, answer.reason);
      return;
    }
    FileTypes.refreshMounts();
    navigation.path = answer.path;
    navigation.hidden = answer.hidden;
    // The labs model also removes watches through its once-decoded URL. Retire
    // the complete per-folder model, so encoded names cannot retain old watches.
    navigation.source = sourceFactory.createObject(root, {
                                                     targetPath: answer.path
                                                   });
  }

  function _reject(navigation, path, reason) {
    _retire();
    _reportFolder(navigation.recovering ? "health" : "navigation", path, reason);
    navigationFinished(navigation, false);
  }

  function _report(owner, text) {
    _errorOwner = owner;
    _errorText = text;
    _status = "error";
  }

  function _reportFolder(owner, path, reason) {
    path = path.replace(/\/+$/, "") || "/";
    _report(owner, I18n.tr("widgets.file-picker.open-folder-error", {
                             path: path.slice(path.lastIndexOf("/") + 1) || "/",
                             reason: I18n.tr("widgets.file-picker.folder-reason-" + reason)
                           }));
  }

  // The new model has listed its target. Until here the previous folder, its
  // rows and its history stayed published together.
  function _publish(navigation) {
    if (_publication)
      historyLeaving();
    if (navigation !== _navigation)
      return;
    var previous = _source;
    var next = State.publish(_publication, navigation);
    navigation.restore = next.restore;
    _relisting = false;
    _publication = next.publication;
    if (previous)
      previous.destroy();
    Qt.callLater(_complete, navigation);
  }

  function _complete(navigation) {
    if (navigation !== _navigation)
      return;
    _navigation = null;
    if (navigation.recovering)
      _errorText = "";
    _status = "ready";
    listingChanged();
    if (navigation.restore !== null)
      historyRestored(navigation.restore);
    navigationFinished(navigation, true);
  }

  // refused: the target was already gone when the model was pointed at it.
  function _sourceReported(source, refused) {
    var navigation = _navigation;
    if (!navigation || source !== navigation.source || source === _source)
      return;
    if (refused || source.status === FolderListModel.Null) {
      _reject(navigation, navigation.path, "missing");
    } else if (source.status === FolderListModel.Ready) {
      var loaded = PortalPaths.folderModelPath(source.folder.toString());
      if (loaded.ok && loaded.path === navigation.path)
        _publish(navigation);
      else
        _reject(navigation, navigation.path, "unavailable");
    }
  }

  // One check at a time. A tick during a slow check asks for one more after it
  // and never discards the answer that is on its way.
  function _checkHealth() {
    if (_health) {
      _healthAgain = true;
      return;
    }
    var health = {};
    _health = health;
    _inspectFolder(healthCheck, currentPath, answer => root._healthChecked(health, answer));
  }

  function _healthChecked(health, answer) {
    if (health !== _health)
      return;
    var again = _healthAgain;
    _health = null;
    _healthAgain = false;
    var action = State.healthAction(answer, currentPath, _status === "error" && _errorOwner === "health");
    if (!answer.ok)
      _reportFolder("health", answer.path || currentPath, answer.reason);
    else if (answer.hidden !== _publication.hidden)
      _publication = Object.assign({}, _publication, {
                                     hidden: answer.hidden
                                   });
    if (action === "leave")
      _begin(answer.parent, -1, false);
    else if (action === "recover")
      _begin(currentPath, -1, true);
    else if (again)
      _checkHealth();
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
    return path.slice(0, path.lastIndexOf("/")) || "/";
  }

  function up() {
    navigate(parentPath(currentPath));
  }
  function refresh() {
    // Another folder on its way in is already a fresh read.
    if (!_navigation || (_navigation.path || _navigation.target) === currentPath)
      navigate(currentPath);
  }

  // Consumers use this projection for cursor/selection lookup, never a copied
  // listing. The model itself is passed straight to grid/list delegates.
  function entryCount() {
    return _listedSource() ? listing.rowCount() : 0;
  }

  // The published model, once the proxy has switched to it. Between the two,
  // proxy rows belong to the previous folder and must not be read through it.
  // Asks the publication itself: _source may not have followed it yet.
  function _listedSource() {
    var source = _publication ? _publication.source : null;
    return _listingInitialized && source && listing.model === source ? source : null;
  }

  function entry(index) {
    if (index < 0 || index >= entryCount())
      return null;
    var row = listing.mapToSource(listing.index(index, 0)).row;
    var source = _listedSource();
    return {
      name: source.get(row, "fileName"),
      path: source.get(row, "filePath"),
      directory: source.isFolder(row),
      size: source.get(row, "fileSize"),
      modified: source.get(row, "fileModified")
    };
  }

  function indexOfPath(path) {
    if (!_listedSource())
      return -1;
    // Selection may resolve every selected path during a range/filter update.
    // One derived index per model revision avoids quadratic model traversals.
    if (_pathIndexRevision !== _listingRevision) {
      var indices = Object.create(null);
      for (var i = 0; i < entryCount(); i++)
        indices[entry(i).path] = i;
      _pathIndices = indices;
      _pathIndexRevision = _listingRevision;
    }
    var index = _pathIndices[path];
    return index === undefined ? -1 : index;
  }

  onSortKeyChanged: listing.invalidateSorter()
  onSortDescendingChanged: listing.invalidateSorter()
  on_PriorityPathsChanged: listing.invalidateSorter()
  onShowHiddenChanged: listing.invalidate()
  onNameFilterChanged: listing.invalidate()
  onFilterTextChanged: listing.invalidate()
  onSaveFilterTextChanged: listing.invalidate()

  Connections {
    target: FileTypes
    function onFiltersChanged() {
      listing.invalidate();
    }
  }

  Component {
    id: sourceFactory
    FolderListModel {
      id: folderModel
      required property string targetPath
      property bool primed: false
      // componentComplete() has a separate, once-decoded existence check. Prime
      // on root before assigning the adapted target, and never expose that
      // priming listing. Its Ready edge also drains the initial worker scan.
      folder: "file:///"
      showHidden: true
      showDotAndDotDot: false
      sortField: FolderListModel.Unsorted
      property bool pointing: false
      property bool refused: false
      // A target that no longer exists resets the model at once and reports no
      // new status, since clearing the folder already left it Null.
      onModelReset: if (pointing)
                      refused = true
      onStatusChanged: {
        if (pointing)
          return;
        if (primed) {
          root._sourceReported(folderModel, false);
        } else if (status === FolderListModel.Ready) {
          pointing = true;
          folder = "";
          refused = false;
          folder = PortalPaths.folderModelUri(targetPath).uri;
          pointing = false;
          primed = true;
          if (refused)
            root._sourceReported(folderModel, true);
        }
      }
      // The proxy stays silent when the row Qt names here is filtered out, and
      // for a replaced file Qt names the last row, not the one that changed.
      onDataChanged: if (root._source === folderModel)
                       root.listingChanged()
      // Qt removes every row and inserts them again when a file appears or
      // goes, and reports the count once both are done.
      onRowsAboutToBeRemoved: if (root._source === folderModel)
                                root._relisting = true
      onCountChanged: if (root._source === folderModel) {
                        root._relisting = false;
                        root.listingChanged();
                      }
    }
  }

  // The proxy needs a source before the first folder is ready. Do not expose
  // the proxy or query it before Qt has initialized that source binding.
  ListModel {
    id: emptySource
  }
  SortFilterProxyModel {
    id: listing
    model: root._source || emptySource
    Component.onCompleted: {
      root._listingInitialized = true;
      root.listingChanged();
    }
    filters: FunctionFilter {
      function filter(fileName: string, fileIsDir: bool): bool {
        var name = fileName.toLowerCase();
        return (root.showHidden || !fileName.startsWith(".")) && (fileIsDir || FileTypes.matchesFilter(fileName, root.nameFilter)) && name.includes(root.filterText.toLowerCase()) && name.includes(root.saveFilterText.toLowerCase());
      }
    }
    sorters: [
      FunctionSorter {
        enabled: root._priorityPaths.size > 0
        priority: 0
        function compare(lhs: PathRole, rhs: PathRole): int {
          return Paths.comparePriorityPaths(root._priorityPaths, lhs.filePath, rhs.filePath);
        }
      },
      RoleSorter {
        roleName: "fileIsDir"
        sortOrder: Qt.DescendingOrder
        priority: 1
      },
      RoleSorter {
        roleName: "fileSize"
        enabled: root.sortKey === "size"
        sortOrder: root.sortDescending ? Qt.DescendingOrder : Qt.AscendingOrder
        priority: 2
      },
      StringSorter {
        roleName: "fileSuffix"
        enabled: root.sortKey === "type"
        caseSensitivity: Qt.CaseInsensitive
        sortOrder: root.sortDescending ? Qt.DescendingOrder : Qt.AscendingOrder
        priority: 2
      },
      RoleSorter {
        roleName: "fileModified"
        enabled: root.sortKey === "modified"
        sortOrder: root.sortDescending ? Qt.DescendingOrder : Qt.AscendingOrder
        priority: 2
      },
      StringSorter {
        roleName: "fileName"
        numericMode: true
        locale: Qt.locale().name === "C" ? Qt.locale("en_US") : Qt.locale()
        caseSensitivity: Qt.CaseInsensitive
        sortOrder: root.sortDescending ? Qt.DescendingOrder : Qt.AscendingOrder
        priority: 3
      }
    ]
  }
  component PathRole: QtObject {
    property string filePath
  }

  Connections {
    target: listing
    function onModelReset() {
      root._rowsChanged();
    }
    function onRowsInserted() {
      root._rowsChanged();
    }
    function onRowsRemoved() {
      root._rowsChanged();
    }
    function onLayoutChanged() {
      root._rowsChanged();
    }
    function onDataChanged() {
      root._rowsChanged();
    }
  }

  Timer {
    interval: 1500
    repeat: true
    running: root.currentPath !== "" && root.status !== "loading"
    onTriggered: root._checkHealth()
  }
}
