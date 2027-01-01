pragma Singleton
import ConfigQml 1.0

import QtQuick
import Quickshell
import "../Helpers/ManagedCaptures.js" as Captures
import "../Helpers/ScreenOverrideEdits.js" as ScreenOverrides
import "../Helpers/SettingsDefaults.js" as Defaults
import "../Helpers/SettingsDraftEditor.js" as DraftEditor
import "../Helpers/SettingsEditQueue.js" as EditQueue
import "../Helpers/SettingsListCommands.js" as Lists
import "../Helpers/SettingsPresentation.js" as Presentation
import "Migrations/SettingsMigrationSource.js" as Migration
import "Migrations"
import qs.Commons

Singleton {
  id: root
  readonly property var data: owner.values
  readonly property alias store: owner
  readonly property bool readOnly: Quickshell.env("ATMOSPHERA_LOCKSCREEN") === "1"
  readonly property int settingsVersion: 68
  readonly property string shellName: SettingsPaths.shellName
  readonly property string configDir: SettingsPaths.configDir
  readonly property string cacheDir: SettingsPaths.cacheDir
  readonly property string stateDir: SettingsPaths.stateDir
  readonly property string settingsFile: SettingsPaths.settingsFile
  readonly property string overridesDir: SettingsPaths.overridesDir
  readonly property string defaultAvatar: Quickshell.env("HOME") + "/.face"
  readonly property string defaultVideosDirectory: Quickshell.env("HOME") + "/Videos"
  readonly property string defaultWallpapersDirectory: Quickshell.env("HOME") + "/Pictures/Wallpapers"
  property bool isDebug: Quickshell.env("ATMOSPHERA_DEBUG") === "1"
  property bool isLoaded: false
  property bool isFreshInstall: false
  property bool shouldOpenSetupWizard: false
  readonly property bool directoriesCreated: owner.ready
  readonly property bool sectionsReady: owner.ready
  property bool _managedBindings: false
  property bool _bindingsUnresolved: false
  property var _groups: Object.create(null)
  property var _groupOrder: []
  property var _groupPaths: Object.create(null)
  // The keys of withdrawn requests, and captures that wait for an earlier one
  property var _withdrawn: Object.create(null)
  property var _capturesToCome: []
  property string _acceptedEnvironment: "none"
  // Edits that arrive while an earlier one is still being saved have their turn
  // here. Plain values don't need it: the store reads and orders those itself.
  readonly property var _editQueue: EditQueue.create(owner, Lists.settled, root._later, code => Logger.w("Settings", "A change was refused after its editor was closed:", code))

  signal settingsLoaded
  signal settingsSaved
  signal settingsSaveFailed(string message)
  signal settingsSaveCompleted(var result)
  signal settingsReloaded
  signal settingExternallyChanged(string path)
  signal bindingsEnvironmentRequested(string environment, string captureToken)
  signal bindingsResetRequested(var path)
  signal effectiveSettingsChanged(string section)

  MigrationEffects {
    id: migrationEffects
    stateDir: root.stateDir
    configDir: root.configDir
    cacheDir: root.cacheDir
    report: root._reportMigrationEffects
  }

  SettingsStore {
    id: owner
    readOnly: root.readOnly
    legacyFile: root.settingsFile
    overridesDirectory: root.overridesDir.slice(0, -1)
    evidencePath: root.cacheDir + "settings-conflicts"
    homeDirectory: Quickshell.env("HOME")
    defaultFont: Application.font.family
    fixedFont: "monospace"
    onStatusChanged: {
      root._editQueue?.advance();
      if (ready && !root.isLoaded) {
        root.isFreshInstall = sourceStates.every(function (state) {
          return state.presence === "absent";
        });
        root.shouldOpenSetupWizard = root.isFreshInstall;
        root.isLoaded = true;
        root.settingsLoaded();
      } else if (status === ConfigStore.Error) {
        Logger.e("Settings", "Settings owner failed:", error);
      }
    }
    onSettingValuesChanged: paths => {
      var sections = Object.create(null);
      for (var path of paths) {
        if (path.length && !sections[path[0]]) {
          sections[path[0]] = true;
          root.effectiveSettingsChanged(path[0]);
        }
      }
    }
    onCompleted: result => {
      root._editQueue?.advance();
      root._tidyWithdrawn(result.operation);
      if (["save", "saveSelected", "autosave", "flush", "close", "saveGroup", "retryGroup", "apply", "overlayApply", "overlayReset", "importProfile"].indexOf(result.operation) === -1 && !(result.operation === "retainGroup" && result.status === "failed"))
        return;
      root.settingsSaveCompleted(result);
      if (result.status === "saved")
        root.settingsSaved();
      else if (result.status === "failed")
        root.settingsSaveFailed(result.error?.code || "settings-save");
    }
    onSourceError: error => Logger.e("Settings", "Source error:", error.code, error.sourceId)
    onSourceWarning: warning => {
      if (warning.code === "unknown-setting")
        Logger.w("Settings", "Ignoring unknown setting:", warning.path.join("."));
      else
        Logger.w("Settings", "Source warning:", warning.code, warning.sourceId);
    }
    onSourceAccepted: event => {
      for (var fact of event.facts) {
        if (fact.path.join(".") === "bindings.environment") {
          var previousEnvironment = root._acceptedEnvironment;
          root._acceptedEnvironment = fact.present ? fact.value : "none";
          if (root.isLoaded && event.origin === "external" && root._acceptedEnvironment !== previousEnvironment)
            root.bindingsEnvironmentRequested(root._acceptedEnvironment, "");
        }
      }
      if (root.isLoaded && event.origin === "external") {
        for (var path of event.changedPaths)
          root.settingExternallyChanged(path.join("."));
        root.settingsReloaded();
      }
    }
    onProjectionEffects: event => root._migrationEffects(event.effects)
  }

  function ensureTrailingSlash(path) {
    return path.endsWith("/") ? path : path + "/";
  }
  function preprocessPath(path) {
    if (typeof path !== "string")
      return path;
    return path === "~" ? Quickshell.env("HOME") : path.startsWith("~/") ? Quickshell.env("HOME") + path.substring(1) : path;
  }
  function getDefaultValue(path) {
    return Defaults.defaultValue(typeof path === "string" ? path.split(".") : path);
  }
  function presentationSection(section) {
    return Presentation.presentationSection(root, section);
  }
  function isValueChanged(path, value) {
    var initial = getDefaultValue(path);
    return initial !== undefined && (typeof value === "object" ? JSON.stringify(value) !== JSON.stringify(initial) : value !== initial);
  }
  function formatDefaultValueForTooltip(path) {
    var value = getDefaultValue(path);
    if (value === undefined)
      return "";
    if (Array.isArray(value))
      return value.length ? "[" + value.length + " items]" : "(empty)";
    if (value !== null && typeof value === "object")
      return "(object)";
    return value === "" ? "(empty)" : String(value);
  }
  function getPathValue(object, path) {
    var value = object;
    for (var part of (typeof path === "string" ? path.split(".") : path)) {
      if (value === null || value === undefined)
        return undefined;
      value = value[part];
    }
    return value;
  }
  function isKnownSchemaPath(path) {
    return owner.info(typeof path === "string" ? path.split(".") : path).declared === true;
  }
  function setPathValue(object, path, value, prefix) {
    if (!isKnownSchemaPath(prefix ? prefix + "." + path : path))
      return false;
    var parts = path.split(".");
    var parent = object;
    for (var i = 0; i < parts.length - 1; ++i)
      parent = parent[parts[i]];
    parent[parts[parts.length - 1]] = value;
    return true;
  }
  function filePathFor(section) {
    return section === "legacy" ? settingsFile : overridesDir + section + ".json";
  }
  function effectiveDiskEnvironment() {
    return _acceptedEnvironment;
  }
  function _later(callback) {
    Qt.callLater(callback);
  }
  function createRecordListEditor(path, address, additional, options) {
    return Lists.create(owner, path, address, additional, options, root._later, root._editQueue);
  }
  function createEditor(path) {
    return DraftEditor.create(owner, path, root._later, root._editQueue);
  }
  function modelIsCurrent(path, model) {
    var info = owner.info(path);
    return Lists.settled(info) && info.publicationGeneration === model.generation;
  }
  function saveSelected(paths, callback) {
    return typeof callback === "function" ? owner.saveSelected(paths, callback) : owner.saveSelected(paths);
  }
  function saveImmediate(callback) {
    return typeof callback === "function" ? owner.save(callback) : owner.save();
  }
  function saveResult(callback) {
    return saveImmediate(callback);
  }
  function saveWallpaperRetarget(changes, callback) {
    const identity = "wallpaper-builtin-retarget-v7";
    if (!changes.length) {
      callback(true);
      return;
    }
    const paths = changes.map(change => change[0]);
    const edits = changes.map(([path, value]) => ({
      path,
      value,
      present: true
    }));
    root._retain(identity, paths, edits, function settleWallpaperRetarget(result) {
      if (result.status === "saved")
        root.releaseManagedRequest(identity);
      callback(result.status === "saved");
    });
  }
  function beginManagedBindings() {
    _managedBindings = true;
  }
  function setBindingsUnresolved(value) {
    _bindingsUnresolved = value;
  }

  // Application request IDs select immutable native captures, not saved values.
  // Only tokens and ordering live here. The worker owns bodies, bases and retries.
  function _groupState(key) {
    return _groups[key] ? owner.groupInfo(_groups[key]).state : "capturing";
  }
  // The unsaved captures, in their order, that have a setting in common with these paths.
  // One of other settings would only hold a new one up.
  function _unsaved(keys, paths) {
    return keys.filter(function (key) {
      return Captures.unresolved(root._groupState(key)) && Captures.overlap(root._groupPaths[key], paths);
    });
  }
  function _saveGroup(token, callback) {
    var state = owner.groupInfo(token).state;
    return state === "stopped" ? owner.retryGroup(token, callback) : owner.saveGroup(token, callback);
  }
  function _retain(key, paths, edits, callback, retained) {
    if (_withdrawn[key]) {
      if (typeof callback === "function")
        callback({
                   status: "failed",
                   error: {
                     code: "request-withdrawn"
                   }
                 });
      return;
    }
    if (_groups[key]) {
      _saveGroup(_groups[key], callback);
      return;
    }
    var unsaved = _unsaved(Object.keys(_groupPaths), paths);
    // The store refuses a capture whose predecessor is still on its way.
    if (unsaved.some(function (other) {
      return root._groupState(other) !== "stopped";
    })) {
      _capturesToCome.push(function () {
        root._retain(key, paths, edits, callback, retained);
      });
      return;
    }
    var earlier = unsaved.find(function (other) {
      return root._withdrawn[other];
    });
    if (!earlier) {
      _capture(key, paths, edits, callback, retained);
      return;
    }
    // It can't drop one either: what a withdrawn request left behind is saved first.
    // If that fails, so would this one.
    owner.retryGroup(_groups[earlier], function (result) {
      if (result.status === "failed") {
        if (typeof callback === "function")
          callback(result);
      } else
        root._retain(key, paths, edits, callback, retained);
    });
  }
  function _capture(key, paths, edits, callback, retained) {
    var dependencies = _unsaved(_groupOrder, paths).map(function (other) {
      return root._groups[other];
    });
    _groupPaths[key] = paths;
    owner.retainGroup({
                        requestKey: key,
                        paths: paths,
                        edits: edits,
                        dependencies: dependencies
                      }, function (result) {
                        if (result.status !== "retained") {
                          delete root._groupPaths[key];
                          if (typeof callback === "function")
                            callback(result);
                          return;
                        }
                        root._groups[key] = result.groupToken;
                        root._groupOrder.push(key);
                        if (typeof retained === "function")
                          retained();
                        root._saveGroup(result.groupToken, callback);
                      });
  }
  function saveBindingsEnvironment(environment, callback, identity, captureToken, resetPath, captured) {
    if (captureToken) {
      _groups[identity] = captureToken;
      _groupPaths[identity] = [["bindings"]];
      _saveGroup(captureToken, callback);
      return;
    }
    if (resetPath) {
      _retain(identity, [["bindings"]], [
                {
                  path: resetPath,
                  present: false
                }
              ], callback, function () {
                if (typeof captured === "function")
                  captured(root.data.bindings.environment);
              });
      return;
    }
    _retain(identity, [["bindings"]], [
              {
                path: ["bindings", "environment"],
                present: true,
                value: environment
              }
            ], callback);
  }
  readonly property var setupPaths: [["general", "scaleRatio"], ["bar", "position"], ["wallpaper", "directory"], ["colorSchemes"], ["dock"]]
  function _setupKey(identity) {
    return identity + ":setup";
  }
  function saveSetupWork(work, callback, identity) {
    // Invalid application IDs still enter the native ordered completion queue.
    if (!identity) {
      owner.saveGroup("", callback);
      return false;
    }
    _retain(_setupKey(identity), setupPaths, [
              {
                path: ["general", "scaleRatio"],
                present: true,
                value: work.scaleRatio
              },
              {
                path: ["bar", "position"],
                present: true,
                value: work.barPosition
              },
              {
                path: ["wallpaper", "directory"],
                present: true,
                value: work.wallpaperDirectory
              }
            ], callback);
  }
  function _release(key) {
    if (_groups[key] && _groupState(key) === "succeeded") {
      owner.releaseGroup(_groups[key]);
      delete _groupPaths[key];
      _groupOrder = _groupOrder.filter(function (other) {
        return other !== key;
      });
    }
  }
  function releaseManagedRequest(identity) {
    _release(identity);
    _release(_setupKey(identity));
  }
  // This request saves nothing more. What it has captured already is not lost and holds
  // nothing up: a style is saved with the next one that is chosen, and what the setup
  // wizard collected with the next save, like any other edit.
  function withdrawManagedRequest(identity) {
    _withdrawn[identity] = true;
    _withdrawn[_setupKey(identity)] = true;
    _tidyWithdrawn("");
  }
  function _leftBehind() {
    return Object.keys(_withdrawn).filter(function (key) {
      return root._groupPaths[key];
    });
  }
  function _tidyWithdrawn(operation) {
    var keys = _leftBehind();
    for (var key of keys)
      _release(key);
    if (Captures.savesEdits(operation)) {
      for (var setup of _unsaved(keys, setupPaths)) {
        if (_groupState(setup) === "stopped")
          owner.retryGroup(_groups[setup]);
      }
    }
    var waiting = _capturesToCome;
    _capturesToCome = [];
    for (var capture of waiting)
      capture();
  }
  function _reset(path) {
    if (_managedBindings && path[0] === "bindings") {
      // Queue the intent first. Only the FIFO head may reserve native bindings
      // paths; a later reset cannot become an earlier request's dependency.
      root.bindingsResetRequested(path.slice());
      return;
    }
    owner.reset(path, "user");
    // Off has to be stored, or an opacity that is still stored would turn it on again
    if (Migration.dropsDockOpacityChoice(path))
      data.dock.useSeparateOpacity = false;
    owner.saveSelected([path]);
  }
  function resetSection(key) {
    _reset([key]);
  }
  function resetValue(path) {
    _reset(path.split("."));
  }

  function _findScreenOverride(screenName) {
    var overrides = presentationSection("bar").screenOverrides;
    if (!overrides)
      return null;
    for (var i = 0; screenName && i < overrides.length; ++i)
      if (overrides[i] && overrides[i].name === screenName)
        return overrides[i];
    return null;
  }
  function _findScreenOverrideIndex(screenName) {
    var overrides = data.bar.screenOverrides;
    if (!overrides)
      return -1;
    for (var i = 0; screenName && i < overrides.length; ++i)
      if (overrides[i] && overrides[i].name === screenName)
        return i;
    return -1;
  }
  function isScreenOverrideEnabled(screenName) {
    var row = _findScreenOverride(screenName);
    return !!row && row.enabled !== false;
  }
  function getBarPositionForScreen(screenName) {
    var row = _findScreenOverride(screenName);
    return row && row.enabled !== false && row.position !== undefined ? row.position : presentationSection("bar").position || "top";
  }
  function getBarWidgetsForScreen(screenName) {
    var row = _findScreenOverride(screenName);
    return row && row.enabled !== false && row.widgets !== undefined ? row.widgets : data.bar.widgets;
  }
  function getBarDensityForScreen(screenName) {
    var row = _findScreenOverride(screenName);
    return row && row.enabled !== false && row.density !== undefined ? row.density : presentationSection("bar").density || "default";
  }
  function getBarDisplayModeForScreen(screenName) {
    var row = _findScreenOverride(screenName);
    return row && row.enabled !== false && row.displayMode !== undefined ? row.displayMode : data.bar.displayMode || "always_visible";
  }
  function hasScreenOverride(screenName, property) {
    var row = _findScreenOverride(screenName);
    return !!row && (property ? Object.prototype.hasOwnProperty.call(row, property) : Object.keys(row).some(function (key) {
      return key !== "name";
    }));
  }
  function getScreenOverrideEntry(screenName) {
    return _findScreenOverride(screenName);
  }
  // A change to one monitor's settings, worked out from the monitors as they are at
  // its turn. The result of a refused change is logged and passed to the callback.
  function _editScreenOverrides(screenName, edits, callback) {
    var editor = createRecordListEditor(["bar", "screenOverrides"], []);
    if (!editor) {
      Logger.w("Settings", "Bar settings of", screenName, "can't be changed before the settings are loaded");
      return false;
    }
    return editor.submit(edits, function (result) {
      editor.detach();
      if (result.status === "failed")
        Logger.w("Settings", "Bar settings of", screenName, "not changed:", result.error?.code);
      if (typeof callback === "function")
        callback(result);
    });
  }
  function setScreenOverride(screenName, field, value, callback) {
    if (!screenName || typeof field !== "string" || !field || value === undefined)
      return false;
    var owned = owner.copyValue([value])[0];
    return _editScreenOverrides(screenName, rows => ScreenOverrides.setField(rows, screenName, field, owned), callback);
  }
  function clearScreenOverride(screenName, field, callback) {
    return _editScreenOverrides(screenName, rows => ScreenOverrides.clearField(rows, screenName, field), callback);
  }

  function _migrationEffects(effects) {
    if (!readOnly)
      migrationEffects.accept(effects);
  }

  function _reportMigrationEffects(outcome) {
    if (outcome.status === "retry")
      Logger.w("Settings", "Migration effects retrying:", outcome.detail);
    else if (outcome.status === "invalid")
      Logger.e("Settings", "Migration effects rejected:", outcome.detail);
    else
      Logger.d("Settings", "Migration effects completed");
  }
}
