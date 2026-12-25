pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../Helpers/QtObj2JS.js" as QtObj2JS
import qs.Commons

// Centralized shell state management for small cache files
Singleton {
  id: root

  property string stateFile: ""
  property bool isLoaded: false

  // State properties for different services
  readonly property alias data: adapter

  // Signals for state changes
  signal displayStateChanged
  signal notificationsStateChanged
  signal changelogStateChanged
  signal colorSchemesListChanged

  Component.onCompleted: {
    // Setup state file path (needs Settings to be available)
    Qt.callLater(() => {
      if (typeof Settings !== 'undefined' && Settings.cacheDir) {
        stateFile = Settings.cacheDir + "shell-state.json";
        stateFileView.path = stateFile;
      }
    });
  }

  // FileView for shell state
  FileView {
    id: stateFileView
    printErrors: false
    watchChanges: false

    adapter: JsonAdapter {
      id: adapter

      // CompositorService: display scales
      property var display: ({})

      // NotificationService: notification state
      property var notificationsState: ({
                                          lastSeenTs: 0
                                        })

      // Version: changelog state
      property var changelogState: ({
                                      lastSeenVersion: ""
                                    })

      // SchemeDownloader: color schemes list
      property var colorSchemesList: ({
                                        schemes: [],
                                        timestamp: 0
                                      })

      // UI state: settings panel, etc.
      property var ui: ({
                          settingsSidebarExpanded: true
                        })

      // Launcher app usage counts
      property var launcherUsage: ({})
    }

    onLoaded: {
      if (root.isState(text())) {
        Logger.d("ShellState", "Loaded state file");
        root._stateRead(true);
      } else {
        Logger.e("ShellState", "The state file is damaged and stays as it is. Changes last until the shell stops:", root.stateFile);
        root._stateRead(false);
      }
    }

    onLoadFailed: error => {
      if (error === 2) {
        // File doesn't exist, will be created on first write
        root._stateRead(true);
        Logger.d("ShellState", "State file doesn't exist, will create on first write");
      } else {
        Logger.e("ShellState", "The state file can't be read and stays as it is. Changes last until the shell stops:", root.stateFile, error);
        root._stateRead(false);
      }
    }
  }

  // A change made before the file was read waits for it: a write then would
  // replace everything else in the file with defaults.
  function _stateRead(writable) {
    _writable = writable;
    isLoaded = true;
    if (saveQueued)
      saveTimer.restart();
  }

  // Whether the content of the file is a state, or holds nothing to lose
  function isState(content: string): bool {
    if (!content.trim())
      return true;
    try {
      const state = JSON.parse(content);
      return state !== null && typeof state === "object" && !Array.isArray(state);
    } catch (error) {
      return false;
    }
  }

  // Launcher usage
  function getLauncherUsageCount(key) {
    const m = adapter.launcherUsage;
    if (!m)
      return 0;
    const v = m[key];
    return typeof v === 'number' && isFinite(v) ? v : 0;
  }

  function recordLauncherUsage(key) {
    let counts = Object.assign({}, adapter.launcherUsage || {});
    counts[key] = getLauncherUsageCount(key) + 1;
    adapter.launcherUsage = counts;
    save();
  }

  // Migrate usage from one key to another, merging counts in a single save
  function migrateLauncherUsage(fromKey, toKey) {
    let counts = Object.assign({}, adapter.launcherUsage || {});
    const fromCount = typeof counts[fromKey] === 'number' && isFinite(counts[fromKey]) ? counts[fromKey] : 0;
    const toCount = typeof counts[toKey] === 'number' && isFinite(counts[toKey]) ? counts[toKey] : 0;
    counts[toKey] = toCount + fromCount;
    delete counts[fromKey];
    adapter.launcherUsage = counts;
    save();
  }

  // Debounced save timer
  Timer {
    id: saveTimer
    interval: 500
    onTriggered: performSave()
  }

  // Another try after a failed write, for as long as the state isn't on disk
  Timer {
    id: retryTimer
    interval: 30 * 1000
    onTriggered: performSave()
  }

  property bool saveQueued: false
  // Never replace a file that is there but couldn't be read
  property bool _writable: true
  // The write on its way, and the outcome of the last one
  property var _saving: null
  property string _saveError: ""

  // The lock screen's own process only reads this file. Its copy is as old as the
  // lock, and a write would put that back over what the shell has saved since.
  function save() {
    if (Settings.readOnly)
      return;
    saveQueued = true;
    saveTimer.restart();
  }

  // One write at a time, always of the newest state. It stays queued until the
  // file is known to hold it.
  function performSave() {
    if (!saveQueued || !stateFile || !isLoaded || !_writable || _saving)
      return;
    saveQueued = false;
    retryTimer.stop();
    _saving = saveFactory.createObject(root, {
                                         bytes: serialized()
                                       });
  }

  // Every property declared in the adapter, so that a new one is saved too
  function serialized(): string {
    const state = {};
    for (const key of Object.keys(adapter)) {
      if (key !== "objectName" && typeof adapter[key] !== "function")
        state[key] = adapter[key];
    }
    return JSON.stringify(state, null, 4) + "\n";
  }

  function _saved(error) {
    _saving.destroy();
    _saving = null;
    if (error) {
      if (error !== _saveError)
        Logger.e("ShellState", "Failed to write state file:", error);
      // A change made during the write is saved by its own timer.
      saveQueued = true;
      retryTimer.restart();
    } else {
      Logger.d("ShellState", "Saved state file");
      if (saveQueued && !saveTimer.running)
        saveTimer.restart();
    }
    _saveError = error;
  }

  // Not written through the view above: it would load each finished write back
  // over a newer value, and skip a second write of the same content.
  Component {
    id: saveFactory
    ConfirmedWrite {
      path: root.stateFile
      onSettled: error => root._saved(error)
    }
  }

  // Convenience functions for each service

  // Display state (CompositorService)
  function setDisplay(displayData) {
    adapter.display = displayData;
    save();
    displayStateChanged();
  }

  function getDisplay() {
    return adapter.display || {};
  }

  // Notifications state (NotificationService)
  function setNotificationsState(stateData) {
    adapter.notificationsState = stateData;
    save();
    notificationsStateChanged();
  }

  function getNotificationsState() {
    return adapter.notificationsState || {
      lastSeenTs: 0
    };
  }

  // Changelog state (Version)
  function setChangelogState(stateData) {
    adapter.changelogState = stateData;
    save();
    changelogStateChanged();
  }

  function getChangelogState() {
    return adapter.changelogState || {
      lastSeenVersion: ""
    };
  }

  // Color schemes list (SchemeDownloader)
  function setColorSchemesList(listData) {
    adapter.colorSchemesList = listData;
    save();
    colorSchemesListChanged();
  }

  function getColorSchemesList() {
    return adapter.colorSchemesList || {
      schemes: [],
      timestamp: 0
    };
  }

  // UI state
  function setUiState(stateData) {
    adapter.ui = stateData;
    save();
  }

  function getUiState() {
    return adapter.ui || {
      settingsSidebarExpanded: true
    };
  }

  function setSettingsSidebarExpanded(expanded) {
    let uiState = getUiState();
    uiState.settingsSidebarExpanded = expanded;
    setUiState(uiState);
  }

  function getSettingsSidebarExpanded() {
    return getUiState().settingsSidebarExpanded !== false; // default to true
  }

  // -----------------------------------------------------
  // The cache owns persisted state, not the shell controllers using it.
  // Consumers supply their live state so reading display/cache data cannot
  // construct the panel, widget and plugin registry graph in a locker.
  function buildStateSnapshot(runtimeState) {
    try {
      const settingsData = QtObj2JS.qtObjectToPlainObject(Settings.data);
      const shellStateData = ShellState?.data ? QtObj2JS.qtObjectToPlainObject(ShellState.data) || {} : {};

      return {
        settings: settingsData,
        state: Object.assign({}, runtimeState || {}, {
                               display: shellStateData.display || {},
                               notificationsState: shellStateData.notificationsState || {},
                               changelogState: shellStateData.changelogState || {},
                               colorSchemesList: shellStateData.colorSchemesList || {},
                               ui: shellStateData.ui || {}
                             })
      };
    } catch (error) {
      Logger.e("Settings", "Failed to build state snapshot:", error);
      return null;
    }
  }
}
