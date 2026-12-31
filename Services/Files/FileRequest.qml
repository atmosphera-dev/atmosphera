import QtQuick
import Quickshell
import "../../Helpers/PortalPaths.js" as PortalPaths
import "FilePaths.js" as Paths
import "FileReplaceState.js" as ReplaceState
import "FileSaveNames.js" as SaveNames
import qs.Commons

Scope {
  id: root
  property string method: "open"
  property string appId: ""
  property var options: ({})
  readonly property var appEntry: {
    // Re-resolve when the desktop-entry model finishes loading or changes.
    void DesktopEntries.applications.values;
    return appId ? DesktopEntries.byId(appId) : null;
  }
  readonly property string appName: appEntry ? appEntry.name : ""
  readonly property string appIcon: appEntry ? appEntry.icon : ""
  readonly property string appOptionsLabel: appEntry ? I18n.tr("widgets.file-picker.options-from", {
                                                                 name: appName
                                                               }) : I18n.tr("widgets.file-picker.options-from-app")
  readonly property var choices: options.choices || []
  readonly property FileBrowser browser: requestBrowser
  readonly property FileSelection selection: requestSelection
  property string filterText: ""
  property string saveName: ""
  property string _nameBeforeEdit: ""
  property string openName: ""
  property bool _openNameEdited: false
  readonly property string openDisplayName: _openNameEdited ? openName : Paths.quote(selection.selectedPaths.map(Paths.leaf))
  readonly property bool folderMode: method === "saveFiles" || options.directory === true
  readonly property string folderDisplayName: method === "open" && _openNameEdited ? openName : Paths.folderDisplayName(selection.selectedPaths, browser.currentPath)
  // The newest thing asked for by name, path, drop, selection or navigation.
  // Replacing this object ends every unfinished step of the older ones. A step
  // that waits for a folder records its navigation here, with a file to select
  // or a name to save as once that folder is listed.
  property var _intent: ({})
  // A name this request derived itself, which is not new input.
  property var _derivedName: null
  readonly property var pathResolver: typedPaths
  property bool saveFilterEnabled: true
  property bool autoExtension: true
  readonly property var saveSuffixes: FileTypes.saveSuffixes(currentFilter)
  readonly property string preferredSuffix: saveSuffixes.length ? saveSuffixes[0] : ""
  property bool _namePolicyReady: false
  property var _previousNameFilter: null
  // The filter a name was typed for, while a type change waits for MIME data.
  property var _typeChange: null
  property bool _saveNameEdited: false
  readonly property string saveFilterStem: {
    var name = Paths.leaf(saveName), dot = name.lastIndexOf(".");
    return dot >= 0 ? name.slice(0, dot) : name;
  }
  property var choiceValues: ({})
  property var currentFilter: null
  readonly property string pendingReplace: _pendingReplace
  readonly property int pendingReplaceCount: _replacements.length
  readonly property var pendingReplaceItem: ReplaceState.itemForPath(_replacementItems, _pendingReplace)
  readonly property string errorText: _errorText
  readonly property bool settled: _settled
  readonly property bool busy: _checking || _nameChecking || typedPaths.busy || droppedPath.busy || browser.status === "loading" || browser.operations.busy || browser.operations.renaming || browser.operations.pendingDelete.length > 0
  readonly property string acceptLabel: options.accept_label || I18n.tr(method === "open" ? "widgets.file-picker.open" : "widgets.file-picker.save")
  property alias viewMode: viewSettings.mode
  readonly property FileViewSettings viewSettings: FileViewSettings {
    id: viewSettings
  }
  property bool _settled: false
  property bool _initialized: false
  property bool _waitingMemory: false
  property bool _checking: false
  property bool _nameChecking: false
  property string _pendingReplace: ""
  property string _errorText: ""
  property var _saveFilesNames: []
  property var _replacements: []
  property var _replacementItems: []
  property var _approved: []
  property var _snapshot: null

  signal finished(int response, var results)

  FileCallQueue {
    id: calls
  }

  FileBrowser {
    id: requestBrowser
    filterText: root.filterText
    nameFilter: root.currentFilter
    foldersOnly: root.folderMode
    saveFilterText: root.method === "save" && root.saveFilterEnabled && root._saveNameEdited ? root.saveFilterStem : ""
    onNavigationRequested: (path, context) => {
      root._waitingMemory = false;
      if (context !== root._intent)
        root._beginIntent();
    }
    onNavigationFinished: (navigation, ready) => root._continueIntent(navigation, ready)
    onCurrentPathChanged: {
      root.folderChanged();
    }
    onStatusChanged: {
      if (status === "loading")
        root._invalidateName();
    }
  }

  function _beginIntent() {
    typedPaths.invalidate();
    droppedPath.invalidate();
    _intent = {};
    return _intent;
  }

  function _navigateFor(folder, afterwards) {
    var intent = Object.assign(_beginIntent(), afterwards);
    intent.navigation = requestBrowser.navigate(folder, intent);
  }

  function _continueIntent(navigation, ready) {
    var intent = _intent;
    if (settled || !intent.navigation || intent.navigation !== navigation)
      return;
    _beginIntent();
    if (!ready)
      return;
    if (intent.saveAs) {
      saveName = intent.saveAs;
      calls.enqueueWith(root._acceptFor, _beginIntent());
    } else if (intent.file) {
      var index = requestBrowser.indexOfPath(intent.file);
      if (index >= 0)
        requestSelection.click(index, Qt.NoModifier);
    }
  }

  function _acceptFor(intent) {
    if (intent === _intent)
      accept();
  }

  function folderChanged() {
    clearFilters();
    _invalidateName();
  }

  FilePathResolver {
    id: typedPaths
    basePath: requestBrowser.currentPath
    mode: root.method
    directoryMode: root.options.directory === true
    multiple: root.method === "open" && root.options.multiple === true
    onFailed: reason => root._errorText = I18n.tr("widgets.file-picker." + reason)
    onResolved: function (result) {
      if (root.settled)
        return;
      if (result.action === "navigate") {
        root._navigateFor(result.paths[0], {});
        if (root.method === "open")
          root._openNameEdited = false;
        else if (root.method === "save" && result.source === "name")
          root.saveName = root._nameBeforeEdit;
        root.pathNavigation();
      } else if (result.action === "save") {
        var path = result.paths[0], folder = Paths.parent(path), name = Paths.leaf(path);
        if (!Paths.nameIsText(path) || !root._validName(name)) {
          root._errorText = I18n.tr("widgets.file-picker.invalid-name");
        } else if (folder === requestBrowser.currentPath) {
          root.saveName = name;
          root.accept();
        } else {
          root._navigateFor(folder, {
                              saveAs: name
                            });
        }
      } else if (result.action === "open")
        root._acceptResolved(result.paths, Paths.parent(result.paths[0]));
    }
  }
  signal pathNavigation
  // Drop is a locate intent, never an accept intent (including Save requests).
  function canLocateDrop(urls) {
    return !_settled && !_pendingReplace && !browser.operations.busy && !browser.operations.pendingDelete.length && urls.length === 1 && PortalPaths.qmlUrlToPath(String(urls[0])).ok;
  }
  function locateDrop(urls) {
    if (!canLocateDrop(urls))
      return false;
    var path = PortalPaths.qmlUrlToPath(String(urls[0])).path;
    clearFilters();
    _openNameEdited = false;
    _beginIntent();
    _invalidateName();
    droppedPath.resolve(PortalPaths.pathToUri(path).uri, "drop");
    return true;
  }
  FilePathResolver {
    id: droppedPath
    basePath: requestBrowser.currentPath
    mode: "open"
    onFailed: reason => root._errorText = I18n.tr("widgets.file-picker." + reason)
    onResolved: result => {
      if (root.settled)
        return;
      var path = result.paths[0];
      if (result.action === "navigate") {
        root._navigateFor(path, {});
      } else {
        root._navigateFor(Paths.parent(path), {
                            file: path
                          });
        if (Paths.leaf(path).startsWith("."))
          requestBrowser.showHidden = true;
      }
      root.pathNavigation();
    }
  }
  function submitPath(text, source) {
    if (_settled || _checking || _pendingReplace)
      return;
    _beginIntent();
    _invalidate();
    typedPaths.resolve(text, source || "name");
  }
  function editOpenName(value) {
    openName = value;
    _openNameEdited = true;
    _beginIntent();
    _invalidate();
  }

  FileSelection {
    id: requestSelection
    browser: requestBrowser
    selectable: root.method === "saveFiles" || root.options.directory === true ? "folders" : "files"
    multiple: root.method === "open" && root.options.multiple === true
  }
  Binding {
    target: requestBrowser.operations
    property: "selection"
    value: requestSelection
  }
  Connections {
    target: requestBrowser.operations
    function onRenameApplied(previous, path) {
      // Keep the renamed file visible even when it no longer matches the query.
      root.clearFilters();
      if (root.method === "save" && Paths.nameIsText(previous) && Paths.nameIsText(path) && root.saveName === Paths.leaf(previous))
        root.saveName = Paths.leaf(path);
      if (root.method === "open")
        root._openNameEdited = false;
    }
    function onRenamed(previous, path) {
      requestSelection.click(requestBrowser.indexOfPath(path), Qt.NoModifier);
    }
  }

  function _decode(value, absolute) {
    var result = PortalPaths.decodeBytePath(value);
    if (!result.ok || (absolute && result.path && result.path[0] !== "/"))
      throw new Error(result.error || "Choose an absolute path");
    return result.path;
  }

  function _initialize() {
    if (_settled || _initialized || !FileChooserMemory.ready)
      return;
    _initialized = true;
    try {
      if (!["open", "save", "saveFiles"].includes(method))
        throw new Error("Unknown file chooser method");
      var prefs = FileChooserMemory.preferences;
      browser.sortKey = prefs.sortKey || "name";
      browser.sortDescending = prefs.sortDescending === true;
      browser.showHidden = prefs.showHidden === true;
      viewSettings.restore(prefs.views || {
                             mode: prefs.view
                           });
      saveFilterEnabled = prefs.saveFilter !== false;
      autoExtension = prefs.autoExtension !== false;
      if (method === "saveFiles")
        _saveFilesNames = (options.files || []).map(value => _decode(value, false));
      var folder = options.current_folder !== undefined ? _decode(options.current_folder, true) : "";
      var file = options.current_file !== undefined ? _decode(options.current_file, true) : "";
      if (file)
        folder = browser.parentPath(file);
      saveName = options.current_name !== undefined ? String(options.current_name) : (file ? Paths.leaf(file) : "");
      _nameBeforeEdit = saveName;
      currentFilter = options.current_filter || (options.filters && options.filters.length ? options.filters[0] : null);
      var values = {};
      for (var choice of choices)
        values[choice[0]] = choice[3] || (choice[2].length ? choice[2][0][0] : "false");
      choiceValues = values;
      // Folder availability can change between requests in the same shell.
      // Memory owns that read; wait for its validated snapshot before choosing
      // an app/shared/home fallback, rather than navigating a stale cache hit.
      _waitingMemory = !folder;
      FileChooserMemory.refresh();
      if (folder)
        _navigateFor(folder, {
                       file: file
                     });
      _namePolicyReady = true;
    } catch (e) {
      _errorText = String(e.message);
      _finish(2, {});
    }
  }

  Component.onCompleted: calls.enqueue(_initialize)
  Connections {
    target: FileChooserMemory
    function onReadyChanged() {
      calls.enqueue(root._initialize);
    }
    function onRefreshed() {
      if (root._waitingMemory && !root.settled) {
        root._waitingMemory = false;
        // Only the starting folder arrives here, never a newer intent.
        root.browser.navigate(FileChooserMemory.folderFor(root.appId), root._intent);
      }
    }
  }

  function _invalidate() {
    selectionCheck.stop();
    _checking = false;
    _pendingReplace = "";
    _replacements = [];
    _replacementItems = [];
    _errorText = "";
    _approved = [];
    _snapshot = null;
  }

  function _invalidateName() {
    nameCheck.stop();
    _nameChecking = false;
    _typeChange = null;
    _invalidate();
  }
  onSaveNameChanged: {
    if (saveName !== _derivedName)
      _beginIntent();
    _invalidateName();
  }
  function editSaveName(value) {
    _beginIntent();
    saveName = value;
    _saveNameEdited = true;
  }
  function beginNameEdit() {
    if (_validName(saveName))
      _nameBeforeEdit = saveName;
  }
  function clearFilters() {
    filterText = "";
    _saveNameEdited = false;
  }
  function beginCreateFolder() {
    clearFilters();
    browser.beginCreateFolder();
  }
  Connections {
    target: requestBrowser
    function onFolderCreated(path) {
      requestSelection.click(requestBrowser.indexOfPath(path), Qt.NoModifier);
    }
  }
  onCurrentFilterChanged: {
    var previous = _typeChange ? _typeChange.previous : _previousNameFilter;
    _previousNameFilter = currentFilter;
    _invalidateName();
    if (_namePolicyReady && method === "save" && autoExtension && _validName(Paths.leaf(saveName))) {
      _typeChange = {
        previous: previous
      };
      _changeType();
    }
  }
  Connections {
    target: FileTypes
    function onFiltersChanged() {
      root._changeType();
    }
  }
  // Both suffix lists come from one MIME snapshot. Anything that invalidates
  // the name while that is loading also drops the pending change.
  function _changeType() {
    if (_settled || !_typeChange || FileTypes.mimeLoading)
      return;
    var previous = FileTypes.saveSuffixes(_typeChange.previous);
    _typeChange = null;
    var leaf = Paths.leaf(saveName);
    var changed = saveName.slice(0, saveName.length - leaf.length) + SaveNames.changeType(leaf, previous, FileTypes.saveSuffixes(currentFilter));
    if (changed !== saveName)
      _prepareName(changed, false);
  }
  onAutoExtensionChanged: _invalidateName()
  onChoiceValuesChanged: _invalidateName()
  Connections {
    target: requestSelection
    function onSelectedPathsChanged() {
      root._invalidate();
    }
    function onSelectionEdited() {
      var replacesIntent = typedPaths.busy || droppedPath.busy || !!root._intent.navigation || (root.method === "open" && root._openNameEdited);
      root._beginIntent();
      // Path changes already invalidate through selectedPathsChanged. A second
      // same-path click after double-click activation must not cancel its reply.
      if (replacesIntent)
        root._invalidate();
      if (root.method === "open")
        root._openNameEdited = false;
    }
    function onChosen(path) {
      if (root.method === "save" && Paths.nameIsText(path) && requestSelection.selectedPaths.length === 1 && requestSelection.selectedPaths[0] === path) {
        root._saveNameEdited = false;
        root.saveName = Paths.leaf(path);
      }
    }
  }

  function _validName(name) {
    return typeof name === "string" && name.length > 0 && ![".", ".."].includes(name) && !name.includes("/") && !name.includes("\u0000");
  }

  function setChoice(id, value) {
    var values = Object.assign({}, choiceValues);
    values[id] = value;
    choiceValues = values;
  }

  function activate(index) {
    var item = browser.entry(index);
    if (!item || _settled)
      return;
    if (item.directory)
      browser.navigate(item.path);
    else {
      if (!selection.selectedPaths.includes(item.path))
        selection.click(index, Qt.NoModifier);
      accept();
    }
  }

  function accept() {
    if (_settled || busy || _pendingReplace)
      return;
    if (method === "open" && _openNameEdited) {
      submitPath(openName, "name");
      return;
    }
    if (method === "save" && (saveName.includes("/") || saveName === "~")) {
      submitPath(saveName, "name");
      return;
    }
    if (method === "save" && autoExtension && saveSuffixes.length && _validName(saveName)) {
      var prepared = SaveNames.append(saveName, saveSuffixes);
      if (prepared !== saveName) {
        _prepareName(prepared, true);
        return;
      }
    }
    _acceptResolved();
  }

  // Existence is checked outside the GUI thread, including targets hidden by
  // the listing's filters. Existing files retain their exact name; directories
  // never get turned into a different, apparently valid filename.
  function _prepareName(proposed, accepting) {
    var target = Paths.local(saveName, browser.currentPath, FilePlaces.home);
    if (!target.ok) {
      _errorText = I18n.tr("widgets.file-picker." + target.error);
      return;
    }
    _nameChecking = true;
    nameCheck.run(["-c", _nameCode, JSON.stringify([target.path, saveName, proposed, accepting])], function (answer) {
      root._nameChecking = false;
      var result;
      try {
        result = JSON.parse(answer.stdout);
      } catch (error) {
        result = null;
      }
      if (answer.success && result && typeof result.name === "string") {
        root._derivedName = result.name;
        root.saveName = result.name;
        root._derivedName = null;
        if (accepting)
          root._acceptResolved();
      } else
        root._errorText = I18n.tr("widgets.file-picker.selection-check-failed");
    });
  }
  FileWorker {
    id: nameCheck
  }
  readonly property string _nameCode: Paths.readerCode(Quickshell.shellDir, `
import json, os, sys
path, original, proposed, accepting = json.loads(sys.argv[1])
path = path_bytes(path)
preserve = os.path.lexists(path) if accepting else os.path.isdir(path)
print(json.dumps({'name': original if preserve else proposed}))
`)

  function _acceptResolved(resolvedPaths, typedFolder) {
    if (_settled || busy || _pendingReplace)
      return;
    _errorText = "";
    var paths = [];
    var folder = typedFolder || (method === "saveFiles" && selection.selectedPaths.length ? selection.selectedPaths[0] : browser.currentPath);
    if (method === "open") {
      paths = resolvedPaths || selection.selectedPaths.slice();
      if (options.directory === true && !paths.length)
        paths = [browser.currentPath];
      if (!paths.length) {
        _errorText = I18n.tr("widgets.file-picker.choose-file-first");
        return;
      }
    } else {
      var names = method === "saveFiles" ? _saveFilesNames : [saveName];
      if (!names.length || names.some(name => !_validName(name))) {
        _errorText = I18n.tr("widgets.file-picker.invalid-name");
        return;
      }
      paths = names.map(name => Paths.join(folder, name));
    }
    var selectedChoices = [];
    for (var choice of choices) {
      var value = choiceValues[choice[0]];
      var allowed = choice[2].length ? choice[2].map(item => item[0]) : ["true", "false"];
      if (!allowed.includes(value)) {
        _errorText = I18n.tr("widgets.file-picker.invalid-choice", {
                               name: choice[1]
                             });
        return;
      }
      selectedChoices.push([choice[0], value]);
    }
    var uris = [];
    for (var path of paths) {
      var converted = Paths.uri(path);
      if (!converted.ok) {
        _errorText = converted.error;
        _finish(2, {});
        return;
      }
      uris.push(converted.uri);
    }
    // One immutable-by-ownership input snapshot drives checks and the reply.
    // URI/name preparation happens before the final filesystem check, not after.
    _snapshot = {
      folder: folder,
      paths: paths,
      uris: uris,
      method: method,
      directory: options.directory === true,
      choices: selectedChoices,
      filter: currentFilter
    };
    _validate();
  }

  // Read-only validation; saves return destinations without creating files.
  // A check is stopped when its input changes, so it cannot accept a changed name,
  // folder or selection, or revive a cancelled request.
  readonly property string _validateCode: Paths.readerCode(Quickshell.shellDir, `
import json, os, sys
mode, directory, folder, paths = json.loads(sys.argv[1])
try:
    folder = path_bytes(folder)
    if not os.path.isdir(folder):
        raise ValueError('folder-missing')
    if not os.access(folder, os.R_OK | os.X_OK):
        raise ValueError('folder-unreadable')
    replacements = []
    replacement_items = []
    writable = True
    for value in paths:
        path = path_bytes(value)
        if mode == 'open':
            if not (os.path.isdir(path) if directory else os.path.isfile(path)):
                raise ValueError('wrong-kind')
            if not os.access(path, os.R_OK):
                raise ValueError('file-unreadable')
            writable = writable and os.access(path, os.W_OK)
        else:
            if not os.access(folder, os.W_OK | os.X_OK):
                raise ValueError('folder-unwritable')
            if os.path.lexists(path):
                if not os.path.isfile(path) or not os.access(path, os.W_OK):
                    if not os.path.lexists(path):
                        continue
                    raise ValueError('cannot-replace')
                try:
                    facts = os.stat(path)
                except FileNotFoundError:
                    if not os.path.lexists(path):
                        continue
                    raise ValueError('cannot-replace')
                except OSError:
                    raise ValueError('cannot-replace')
                replacements.append(value)
                replacement_items.append({'path': value, 'name': os.path.basename(path).decode('utf-8', 'replace'), 'size': facts.st_size,
                                          'modified': facts.st_mtime * 1000, 'directory': False})
    print(json.dumps({'ok': True, 'replacements': replacements, 'replacementItems': replacement_items, 'writable': writable}))
except (ValueError, OSError) as e:
    print(json.dumps({'ok': False, 'error': str(e)}))
`)

  FileWorker {
    id: selectionCheck
  }

  function _validate(finalCheck) {
    if (_settled || !_snapshot)
      return;
    _checking = true;
    var input = [_snapshot.method, _snapshot.directory, _snapshot.folder, _snapshot.paths];
    selectionCheck.run(["-c", _validateCode, JSON.stringify(input)], function (answer) {
      root._checking = false;
      var result;
      try {
        result = JSON.parse(answer.stdout);
      } catch (e) {
        result = {
          ok: false,
          error: "selection-check-failed"
        };
      }
      root._validated(result, finalCheck === true);
    });
  }

  function _validated(result, finalCheck) {
    if (_settled || !_snapshot)
      return;
    if (!result.ok) {
      _errorText = I18n.tr("widgets.file-picker." + result.error);
      return;
    }
    _replacementItems = result.replacementItems;
    _replacements = ReplaceState.remaining(result.replacements, _approved);
    if (_replacements.length) {
      _pendingReplace = _replacements[0];
      return;
    }
    // A destination can appear after the initial check or while another target
    // awaits approval. Re-read every final path immediately before the reply.
    if (!finalCheck) {
      _validate(true);
      return;
    }
    var results = {
      uris: _snapshot.uris,
      writable: result.writable,
      choices: _snapshot.choices
    };
    if (_snapshot.filter)
      results.current_filter = _snapshot.filter;
    var folder = _snapshot.folder;
    var prefs = {
      view: viewMode,
      views: viewSettings.snapshot(),
      sortKey: browser.sortKey,
      sortDescending: browser.sortDescending,
      showHidden: browser.showHidden,
      saveFilter: saveFilterEnabled,
      autoExtension: autoExtension
    };
    _finish(0, results);
    FileChooserMemory.remember(appId, folder, prefs);
  }

  function confirmReplace(applyAll) {
    if (_settled || !_pendingReplace || busy)
      return;
    _approved = ReplaceState.approve(_approved, _replacements, method === "saveFiles" && applyAll === true);
    _pendingReplace = "";
    _validate();
  }
  function declineReplace() {
    if (_settled || !_pendingReplace)
      return;
    _invalidate();
  }

  function _finish(response, results) {
    if (_settled)
      return;
    _settled = true;
    requestBrowser.operations.retire();
    _checking = false;
    _nameChecking = false;
    nameCheck.stop();
    selectionCheck.stop();
    _beginIntent();
    _pendingReplace = "";
    finished(response, results);
  }

  function cancel() {
    _finish(1, {});
  }
  function fail(message) {
    _errorText = message;
    _finish(2, {});
  }
}
