pragma Singleton

import ConfigQml 1.0
import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import "../../Helpers/PluginEntryPath.js" as EntryPath
import "../../Helpers/PluginInstallDirectory.js" as InstallDirectory
import "../../Helpers/PluginProfileMigration.js" as PluginProfileMigration
import "../../Helpers/PluginSourceIdentity.js" as SourceIdentity
import "PluginOperationReporter.js" as OperationReporter
import "PluginRetirement.js" as PluginRetirement
import "PluginStoreOutcome.js" as StoreOutcome
import qs.Commons

Singleton {
  id: root

  readonly property string pluginsDir: Settings.configDir + "plugins"
  readonly property string pluginsFile: Settings.configDir + "plugins.json"

  readonly property int currentVersion: 7
  readonly property bool initialProfileReady: root._initialProfileReady
  readonly property var _retiredPlugins: JSON.parse(retiredPluginFile.text())
  property bool _retiringPlugins: false
  signal pluginsRetired(var notices)

  FileView {
    id: retiredPluginFile
    path: Quickshell.shellPath("Assets/Plugins/retired-plugins.json")
    blockLoading: true
  }

  function isRetired(pluginKey) {
    return PluginRetirement.isRetired(root._retiredPlugins, root._retirementPluginId(pluginKey));
  }

  function _retirementPluginId(pluginKey) {
    return root.parseCompositeKey(pluginKey).pluginId;
  }

  readonly property string officialSourceUrl: "https://github.com/atmosphera-dev/atmosphera-plugins"
  readonly property string _legacyOfficialSourceUrl: "https://github.com/alexindigo/atmosphera-plugins"

  // The shell-shipped source's location (read-only distribution payload at
  // builtin/plugins/). Its identity is hashed from this path exactly like
  // any other source — no special-cased constant.
  readonly property string _systemShellDir: SourceIdentity.systemShellDir(Quickshell.shellDir, Quickshell.env("ATMOSPHERA_SYSTEM_SHELL_DIR"))
  readonly property string _builtinPluginsDir: SourceIdentity.builtinPath(root._systemShellDir)
  readonly property string builtinSourceUrl: SourceIdentity.builtinUrl(root._systemShellDir)

  // Registry version as read from plugins.json at load (before any save
  // bumps it) — drives one-time content migrations
  property int _loadedVersion: 0

  // True while plugins.json still has the pre-v5 layout (see migrateV5). save()
  // then writes the loaded version, so an interrupted or failed migration is
  // not stamped as done and runs again on the next start.
  property bool _v5Pending: false
  // Old key -> current key of a v5 migration whose references are not yet saved.
  // It has a file of its own, which a shell that doesn't know it leaves alone:
  // plugins.json already uses the new keys and can't tell the old ones.
  readonly property string _v5KeysFile: Settings.configDir + "plugins-v5-keys.json"
  property var _v5KeyMap: ({})
  // The file is there but holds no key map. It is kept; a new map moves it aside.
  property bool _v5KeysUnusable: false
  // The references are saved; the file goes once plugins.json is too.
  property bool _v5KeysSettled: false
  // The file is older than the map here, and whether a write of it is under way.
  property bool _v5KeysChanged: false
  property bool _v5KeysStoring: false
  // Same for the v6 Hot Corners import (see migrateV6).
  property bool _v6Pending: false
  // v7 installs the new Built-in wallpaper source before rewriting the paths
  // that the shell and standalone locker read at startup.
  property bool _v7Pending: false
  property var _preservedWallpaperPacks: []
  property bool _initialProfileReady: false

  Component.onCompleted: {
    ensurePluginsDirectory();
    bootstrap();
  }

  function _canonicalSourceUrl(url) {
    return url === root._legacyOfficialSourceUrl ? root.officialSourceUrl : url;
  }

  // The official source kept its install identity when its GitHub owner moved.
  // Other sources, including the shell-shipped one, still hash their own URL.
  function generateSourceHash(sourceUrl) {
    const url = root._canonicalSourceUrl(sourceUrl);
    return SourceIdentity.sourceHash(url === root.officialSourceUrl ? root._legacyOfficialSourceUrl : url);
  }

  function sourceReportId(url) {
    return "source:" + root.generateSourceHash(url);
  }

  // Generate composite key: plain ID for null/empty URLs (local-only
  // plugins), "<source-hash>:<id>" for everything else.
  function generateCompositeKey(pluginId, sourceUrl) {
    if (!sourceUrl) {
      return pluginId;
    }
    var hash = generateSourceHash(sourceUrl);
    return hash + ":" + pluginId;
  }

  // Parse composite key back to components
  function parseCompositeKey(compositeKey) {
    var colonIndex = compositeKey.indexOf(":");
    if (colonIndex !== -1 && colonIndex <= 6) {
      return {
        sourceHash: compositeKey.substring(0, colonIndex),
        pluginId: compositeKey.substring(colonIndex + 1)
      };
    }
    return {
      sourceHash: null,
      pluginId: compositeKey
    };
  }

  function isValidPluginId(id) {
    return typeof id === "string" && /^[a-zA-Z0-9_-]+$/.test(id);
  }

  // Get source name by URL
  function getSourceNameByUrl(sourceUrl) {
    sourceUrl = root._canonicalSourceUrl(sourceUrl);
    for (var i = 0; i < root.pluginSources.length; i++) {
      if (root.pluginSources[i].url === sourceUrl) {
        return root.pluginSources[i].name;
      }
    }
    return null;
  }

  // Check if the source URL is from the official/main plugin registry
  function isMainSource(sourceUrl) {
    sourceUrl = root._canonicalSourceUrl(sourceUrl);
    for (var i = 0; i < root.pluginSources.length; i++) {
      if (root.pluginSources[i].url === sourceUrl) {
        return root.pluginSources[i].isOfficial === true;
      }
    }
    return false;
  }

  // Get source name by hash
  function getSourceNameByHash(hash) {
    for (var i = 0; i < root.pluginSources.length; i++) {
      if (generateSourceHash(root.pluginSources[i].url) === hash) {
        return root.pluginSources[i].name;
      }
    }
    return null;
  }

  // Get source URL from plugin state
  function getPluginSourceUrl(compositeKey) {
    var state = root.pluginStates[compositeKey];
    return state ? state.sourceUrl : null;
  }

  // Preserve the first official source record and its preferences if both
  // aliases are configured. Never rewrite state keys or placement/settings IDs.
  function _migrateOfficialSource(sources, states) {
    let changed = false;
    let seen = false;
    const canonical = sources.filter(function (source) {
      const url = root._canonicalSourceUrl(source.url);
      if (url !== root.officialSourceUrl)
        return true;
      if (seen) {
        changed = true;
        return false;
      }
      seen = true;
      if (source.url !== url) {
        source.url = url;
        changed = true;
      }
      return true;
    });
    for (const key of Object.keys(states)) {
      const state = states[key];
      const url = root._canonicalSourceUrl(state.sourceUrl);
      if (state.sourceUrl !== url) {
        state.sourceUrl = url;
        changed = true;
      }
    }
    return {
      sources: canonical,
      changed: changed
    };
  }

  // Signals
  signal pluginsChanged
  property var _pluginWorkingCopies: Object.create(null)
  property var _reloadCallback: null
  property var _registryRead: ({
                                 callback: null
                               })
  property bool _registryWriting: false
  property bool _registryWritePending: false
  // What plugins.json is known to hold; empty after a failed write.
  property string _registryText: ""
  property int _scanGeneration: 0

  FileView {
    id: workingCopyManifest
    blockLoading: true
    printErrors: false
  }

  FileView {
    id: v5KeysFileView
    property int failure: 0
    blockLoading: true
    printErrors: false
    onLoadFailed: error => failure = error
  }

  function reloadFromDisk(callback) {
    if (_reloadCallback || !pluginsFileView.path) {
      Qt.callLater(function () {
        callback({
                   status: "failed",
                   error: {
                     code: "registry-not-ready"
                   }
                 });
      });
      return;
    }
    _reloadCallback = callback;
    Qt.callLater(root._pumpRegistry);
  }
  function _pumpRegistry() {
    if (_registryRead || _registryWriting)
      return;
    if (_registryWritePending) {
      _registryWritePending = false;
      // Capture the latest registry at dispatch, not while another read or
      // write is under way.
      const snapshot = _registrySnapshot();
      if (snapshot !== _registryText) {
        _writeRegistry(snapshot);
        return;
      }
      root._removeV5Keys();
    }
    if (_reloadCallback) {
      _registryRead = {
        callback: _reloadCallback
      };
      pluginsFileView.reload();
    }
  }
  function _registrySnapshot() {
    const profile = {
      version: (root._v5Pending || root._v6Pending || root._v7Pending) ? root._loadedVersion : root.currentVersion,
      states: root.pluginStates,
      sources: root.pluginSources
    };
    if (root._preservedWallpaperPacks.length)
      profile.preservedWallpaperPacks = root._preservedWallpaperPacks;
    return JSON.stringify(profile, null, 2) + "\n";
  }

  // next(error) runs once the write has ended; error is empty when it succeeded.
  function _writeRegistry(snapshot, next = null) {
    root._registryWriting = true;
    registryWriteFactory.createObject(root, {
                                        bytes: snapshot,
                                        next: next
                                      });
  }

  function _registryWritten(bytes, error) {
    root._registryWriting = false;
    root._registryText = error ? "" : bytes;
    if (error)
      Logger.e("PluginRegistry", "saving plugins.json failed:", error);
    else
      root._removeV5Keys();
    Qt.callLater(root._pumpRegistry);
  }

  // Not written through the view that reads it: after a failed write that one
  // skips the same text without a signal, and it takes a failed rename for saved.
  Component {
    id: registryWriteFactory
    ConfirmedWrite {
      id: registryWrite
      property var next: null
      path: root.pluginsFile
      onSettled: error => {
        root._registryWritten(registryWrite.bytes, error);
        if (registryWrite.next)
          registryWrite.next(error);
        registryWrite.destroy();
      }
    }
  }

  function _completeReload(success, operation) {
    Qt.callLater(function () {
      if (root._registryRead !== operation)
        return;
      root._registryRead = null;
      const callback = operation.callback;
      if (!callback)
        root._initialProfileReady = true;
      if (callback)
        root._reloadCallback = null;
      Qt.callLater(root._pumpRegistry);
      if (callback)
        callback({
                   status: success ? "reloaded" : "failed",
                   error: {
                     code: success ? "" : "registry-load"
                   }
                 });
    });
  }
  function _validRegistry(data) {
    function object(value) {
      return value !== null && typeof value === "object" && !Array.isArray(value);
    }
    if (!object(data) || (data.version !== undefined && (!Number.isInteger(data.version) || data.version < 0)))
      return false;
    if (data.preservedWallpaperPacks !== undefined && (!Array.isArray(data.preservedWallpaperPacks) || !data.preservedWallpaperPacks.every(key => typeof key === "string")))
      return false;
    if (data.states !== undefined) {
      if (!object(data.states))
        return false;
      for (const key of Object.keys(data.states)) {
        const state = data.states[key];
        if (!object(state) || (state.enabled !== undefined && typeof state.enabled !== "boolean") || (state.sourceUrl !== undefined && state.sourceUrl !== null && typeof state.sourceUrl !== "string"))
          return false;
      }
    }
    if (data.sources !== undefined) {
      if (!Array.isArray(data.sources))
        return false;
      for (const source of data.sources) {
        if (!object(source))
          return false;
        for (const field of ["url", "path", "name"])
          if (source[field] !== undefined && typeof source[field] !== "string")
            return false;
      }
    }
    return true;
  }

  // In-memory plugin cache (populated by scanning disk)
  property var installedPlugins: ({}) // { pluginId: manifest }
  property var unsupportedPlugins: Object.create(null) // { pluginId: presentation }
  property var pluginStates: ({}) // { pluginId: { enabled: bool } }
  property var pluginSources: [] // Array of { name, url }
  property bool _initialPluginScan: true
  property var previousVersions: ({})
  property var _pendingDataCleanup: ({})

  // File storage (minimal - only states and sources)
  property FileView pluginsFileView: FileView {
    id: pluginsFileView
    path: ""

    onLoaded: {
      const operation = root._registryRead;
      root._registryText = text();
      var data;
      try {
        data = JSON.parse(text());
        if (!root._validRegistry(data))
          throw new Error("invalid registry state");
      } catch (error) {
        Logger.e("PluginRegistry", "Registry load rejected; keeping active state:", error);
        root._completeReload(false, operation);
        return;
      }
      Logger.i("PluginRegistry", "Loaded plugin states from:", path);
      const states = data.states || {};
      const originalSources = data.sources || [];
      const retained = PluginProfileMigration.retainedSources(originalSources);
      const migration = root._migrateOfficialSource(retained, states);
      root.pluginStates = states;
      root.pluginSources = migration.sources;
      root._loadedVersion = data.version === undefined ? root.currentVersion : data.version;
      root._v5Pending = root._loadedVersion < 5;
      root._v6Pending = root._loadedVersion < 6;
      root._v7Pending = root._loadedVersion < 7;
      root._preservedWallpaperPacks = data.preservedWallpaperPacks ?? [];

      var needsSave = migration.changed || retained.length !== originalSources.length;
      for (var i = 0; i < root.pluginSources.length; i++) {
        var src = root.pluginSources[i];
        if (!src.url && src.path) {
          src.url = "file://" + src.path;
          delete src.path;
          needsSave = true;
        }
      }

      // Self-heal: a Built-in source entry still carrying the pre-0.6
      // payload path (…/Plugins) can never load — rewrite it to the
      // current payload path. Plugin-state sourceUrls are NOT touched
      // (the v3 migration intentionally keys off the legacy hash).
      var legacyBuiltinUrl = "file://" + root._systemShellDir + "/Plugins";
      for (var j = 0; j < root.pluginSources.length; j++) {
        var bsrc = root.pluginSources[j];
        if (bsrc.url === legacyBuiltinUrl) {
          Logger.w("PluginRegistry", "Self-healing stale Built-in source path:", root.sourceReportId(bsrc.url));
          bsrc.url = root.builtinSourceUrl;
          needsSave = true;
        }
      }

      if (needsSave) {
        root.save();
      }

      root.migratePluginData(function () {
        root.migrateV7(!operation.callback, function () {
          scanPluginFolder(function (success) {
            root._completeReload(success, operation);
          });
        });
      });
    }

    onLoadFailed: function (error) {
      const operation = root._registryRead;
      if (operation.callback) {
        root._completeReload(false, operation);
        return;
      }
      Logger.w("PluginRegistry", "Failed to load plugins.json, will create it:", error);
      root.pluginStates = {};
      root.pluginSources = [];
      root.scanPluginFolder(function (success) {
        root._completeReload(success, operation);
      });
    }
  }

  function init() {
    Logger.d("PluginRegistry", "Initialized");
    // Force instantiation of PluginService to set up signal listener
    return Service.initialized;
  }

  // Icon set consolidation (v3): noctalia-icons-legacy merged into
  // atmosphera-icons. Bundled plugin copies in the user plugins dir are
  // shell-managed (not user data) and only ever copied on first run, so a
  // package upgrade leaves them stale — remove the legacy copy and refresh
  // the atmosphera-icons copy from the Built-in source. Runs once per user
  // (gated on the registry version read at load).
  function migrateIconSetsV3(protectedKeys, done) {
    if (root._loadedVersion >= 3) {
      done();
      return;
    }

    // NOTE: this is intentionally the LEGACY pre-move payload path — the v3
    // migration matches keys hashed from the old URL. Do not "fix" it to
    // builtinSourceUrl.
    var builtinUrl = "file://" + root._systemShellDir + "/Plugins";
    var cmds = [];
    var statesChanged = false;

    for (var key in root.pluginStates) {
      var state = root.pluginStates[key];
      if (protectedKeys.includes(key) || state.sourceUrl !== builtinUrl) {
        continue; // only touch Built-in source copies
      }
      var dir = root.pluginsDir + "/" + key;
      var dirEsc = dir.replace(/'/g, "'\\''");
      if (key.endsWith(":noctalia-icons-legacy")) {
        Logger.i("PluginRegistry", "v3 migration: removing retired icon set copy:", key);
        cmds.push("rm -rf '" + dirEsc + "'");
        delete root.pluginStates[key];
        statesChanged = true;
      } else if (key.endsWith(":atmosphera-icons")) {
        Logger.i("PluginRegistry", "v3 migration: refreshing atmosphera-icons from package");
        var src = root._builtinPluginsDir + "/atmosphera-icons";
        var srcEsc = src.replace(/'/g, "'\\''");
        cmds.push("rm -rf '" + dirEsc + "' && mkdir -p '" + dirEsc + "' && cp -r '" + srcEsc + "/.' '" + dirEsc + "/'");
      }
    }

    if (cmds.length === 0) {
      done();
      return;
    }

    const build = () => Qt.createQmlObject(`
      import QtQuick
      import Quickshell.Io
      Process {
        command: ["sh", "-c", "${cmds.join(" && ").replace(/"/g, '\\"')}"]
      }
    `, root, "MigrateIconSetsV3");

    OwnedProcess.runBuilt(build, function (result) {
      if (!result.success) {
        Logger.e("PluginRegistry", "v3 icon set migration failed (exit " + OwnedProcess.exitCode(result) + ") — continuing with existing copies");
      }
      if (statesChanged) {
        root.save();
      }
      done();
    });
  }

  // Upgrade refresh: when the installed copy of a built-in plugin no longer
  // matches the shipped directory, re-copy it into the user dir. The comparison
  // is by content (sha256 over sorted relative paths, file bytes and symlink
  // targets; a top-level settings.json is excluded on both sides), so a
  // same-version edit is picked up too. Identical copies are left untouched.
  // Keeps built-in installs fresh across shell updates now that all plugins run
  // from the user folder (settings live outside the plugin dir and are
  // preserved; a legacy in-dir settings.json is carried over).

  function migratePluginData(done) {
    if (root._loadedVersion >= 6) {
      root._applyPluginMigrations([], done);
      return;
    }
    root._runInstallStore(["protected-migration-keys"], function prepareLegacyMigrations(keys, error) {
      if (error) {
        done();
        return;
      }
      root._applyPluginMigrations(keys, done);
    });
  }

  function _applyPluginMigrations(protectedKeys, done) {
    const normalized = root._loadedVersion < 6 ? PluginProfileMigration.normalizeStateSources(root.pluginStates, protectedKeys) : root.pluginStates;
    if (normalized !== root.pluginStates) {
      Logger.i("PluginRegistry", "Migrating plugin data to v2 (adding sourceUrl)");
      root.pluginStates = normalized;
      root.save();
      Logger.i("PluginRegistry", "Migration complete");
    }

    root.migrateIconSetsV3(protectedKeys, function () {
      root.migrateV5(protectedKeys, function () {
        root.migrateV6(protectedKeys, function () {
          done();
        });
      });
    });
  }

  function migrateV7(cold, done) {
    // Live registry reads must not compete with the wallpaper cache writer.
    if (!cold || !root._v7Pending || root._v5Pending || root._v6Pending) {
      done();
      return;
    }
    const shippedKey = root.generateCompositeKey("atmosphera-wallpapers", root.builtinSourceUrl);
    const plan = PluginProfileMigration.planWallpaperCutover(root.pluginStates, root.builtinSourceUrl, shippedKey);
    root._whenSettingsLoaded(function retargetWallpaperProfile(ready) {
      if (!ready) {
        done();
        return;
      }
      root._retargetWallpaperProfile(plan, done);
    });
  }

  function _retargetWallpaperProfile(plan, done) {
    const key = root.generateCompositeKey("builtin-wallpapers", root.builtinSourceUrl);
    const localKey = root.generateCompositeKey("local-disk", root.builtinSourceUrl);
    const values = plan.replace.length ? Settings.store.inputPaths.map(path => [path, Settings.store.copyValue(Settings.getPathValue(Settings.data, path))]) : [];
    const before = new Map(values.map(([path, value]) => [JSON.stringify(path), JSON.stringify(value)]));
    const input = JSON.stringify({
                                   home: Quickshell.env("HOME"),
                                   settings: values,
                                   seedLocalDisk: !Object.prototype.hasOwnProperty.call(root.pluginStates, localKey)
                                 });
    root._runInstallStore(["migrate-wallpapers", key, root._builtinPluginsDir, Settings.cacheDir + "wallpapers.json"].concat(plan.replace), function retargeted(receipt, error) {
      if (error) {
        done();
        return;
      }
      if (!receipt.settings.every(([path]) => before.get(JSON.stringify(path)) === JSON.stringify(Settings.store.copyValue(Settings.getPathValue(Settings.data, path))))) {
        Logger.e("PluginRegistry", "v7 migration: wallpaper settings changed during retarget; will retry next start");
        done();
        return;
      }
      Settings.saveWallpaperRetarget(receipt.settings, function settleWallpaperMigration(saved) {
        if (saved)
          root._finishWallpaperRetarget(key, localKey, plan, receipt);
        else
          Logger.e("PluginRegistry", "v7 migration: could not persist wallpaper settings; will retry next start");
        done();
      });
    }, null, input);
  }

  function _finishWallpaperRetarget(key, localKey, plan, receipt) {
    const states = Object.assign({}, root.pluginStates);
    for (const oldKey of receipt.retired)
      states[oldKey] = Object.assign({}, states[oldKey], {
                                       enabled: false,
                                       retiredWallpaperPack: true
                                     });
    if (!states[key])
      states[key] = {
        enabled: true,
        sourceUrl: root.builtinSourceUrl
      };
    if (receipt.localDiskSeeded && !Object.prototype.hasOwnProperty.call(states, localKey))
      states[localKey] = {
        enabled: true,
        sourceUrl: root.builtinSourceUrl
      };
    root._preservedWallpaperPacks = [...new Set(root._preservedWallpaperPacks.concat(plan.preserve, receipt.preserved))];
    if (root._preservedWallpaperPacks.length)
      Logger.w("PluginRegistry", "v7 migration: leaving unverified wallpaper packs untouched:", root._preservedWallpaperPacks.join(", "));
    root.pluginStates = states;
    root._v7Pending = false;
    root.save();
  }

  function _awaitsWallpaperSeedState(key) {
    if (!root._v7Pending)
      return false;
    return key === root.generateCompositeKey("builtin-wallpapers", root.builtinSourceUrl) || key === root.generateCompositeKey("local-disk", root.builtinSourceUrl);
  }

  // v5 (planned by Helpers/PluginProfileMigration.js, planV5): built-in plugin
  // keys move to the current source hash, retired built-ins are removed, and
  // the placements and lock-screen reference that use them are rewritten.
  // Order: list inputs, plan, backup, key map file, folder and settings-file
  // moves, plugins.json with the new keys, then settings references, then
  // plugins.json with the new version. A failed step stops the
  // migration with _v5Pending still set, so the next start runs it again. The
  // key map file goes once both of the last two are saved. While it is there the
  // references are owed, whatever version another shell gave plugins.json.
  function migrateV5(protectedKeys, done) {
    root._readV5Keys();
    if (root._loadedVersion >= 5) {
      root._resumeV5References(done);
      return;
    }
    var shellPlugins = root._builtinPluginsDir;
    root.runProcess("ListShippedPlugins", ["sh", "-c", 'find "$1" -mindepth 2 -maxdepth 2 -name manifest.json -type f 2>/dev/null; true', "sh", shellPlugins], function (exitCode, shippedText) {
      // Without this list every built-in plugin would count as retired.
      if (exitCode !== 0) {
        root._v5ListFailed("the shipped plugins", done);
        return;
      }
      var shippedIds = [];
      var paths = shippedText.trim() ? shippedText.trim().split("\n") : [];
      for (var i = 0; i < paths.length; i++)
        shippedIds.push(paths[i].split("/").slice(-2)[0]);

      root.runProcess("ListPluginSettings", ["sh", "-c", 'find "$1" -maxdepth 1 -type f -name "*.json" -printf "%f\\n" 2>/dev/null; true', "sh", Settings.configDir + "settings/plugins"], function (exitCode2, namesText) {
        if (exitCode2 !== 0) {
          root._v5ListFailed("the plugin settings files", done);
          return;
        }
        // Names without the .json extension, as the planner expects.
        var files = [];
        var names = namesText.trim() ? namesText.trim().split("\n") : [];
        for (var j = 0; j < names.length; j++) {
          if (names[j].endsWith(".json"))
            files.push(names[j].slice(0, -5));
        }
        root._planV5Migration(shippedIds, files, protectedKeys, done);
      });
    });
  }

  function _readV5Keys() {
    // Discard the previous read, so a missing file cannot reuse its contents.
    v5KeysFileView.path = "";
    v5KeysFileView.failure = 0;
    v5KeysFileView.path = root._v5KeysFile;
    const text = v5KeysFileView.text();
    const keyMap = PluginProfileMigration.parseKeyMap(text);
    root._v5KeyMap = keyMap ?? {};
    root._v5KeysSettled = false;
    root._v5KeysUnusable = !keyMap && v5KeysFileView.failure !== FileViewError.FileNotFound;
    if (root._v5KeysUnusable)
      Logger.e("PluginRegistry", "v5 migration: ignoring an unreadable or invalid key map, file kept:", root._v5KeysFile);
  }

  function _resumeV5References(done) {
    if (Object.keys(root._v5KeyMap).length === 0) {
      done();
      return;
    }
    root._whenSettingsLoaded(function (ready) {
      if (ready) {
        root._finishV5(done);
        return;
      }
      Logger.e("PluginRegistry", "v5 migration: settings unavailable; will retry next start");
      done();
    });
  }

  // Durable once done(true): the content and its name are both on disk. A map
  // that is replaced keeps its date, which tells later backups from earlier ones.
  function _storeV5Keys(keyMap, done) {
    if (Object.keys(keyMap).length === 0) {
      done(true);
      return;
    }
    var s = "set -e\n";
    if (root._v5KeysUnusable)
      s += 'mv -T "$1" "$1.invalid-$(date +%Y%m%d-%H%M%S)"\n';
    s += 'printf "%s\\n" "$2" > "$1.new"\n[ ! -e "$1" ] || touch -r "$1" "$1.new"\nsync "$1.new"\nmv -fT "$1.new" "$1"\nsync "$(dirname "$1")"\n';
    root.runProcess("StoreV5Keys", ["sh", "-c", s, "sh", root._v5KeysFile, JSON.stringify(keyMap)], function (exitCode, out, err) {
      if (exitCode !== 0)
        Logger.e("PluginRegistry", "v5 key map not written:", err.trim());
      done(exitCode === 0);
    });
  }

  // One write at a time, always of the latest map. A failed one is tried again
  // with the next save of the registry.
  function _saveV5Keys() {
    if (!root._v5KeysChanged || root._v5KeysStoring || root._v5KeysSettled)
      return;
    root._v5KeysChanged = false;
    root._v5KeysStoring = true;
    root._storeV5Keys(root._v5KeyMap, function (stored) {
      const changedMeanwhile = root._v5KeysChanged || root._v5KeysSettled;
      root._v5KeysStoring = false;
      if (!stored)
        root._v5KeysChanged = true;
      if (changedMeanwhile)
        root.save();
    });
  }

  // An uninstall ends what is still owed to the plugin. Its old data must not
  // come back when it is installed again. The save after it writes the map.
  function _forgetV5Plugin(pluginId) {
    const left = PluginProfileMigration.withoutPlugin(root._v5KeyMap, pluginId, root.pluginStates[pluginId]);
    const count = Object.keys(left).length;
    if (root._v5KeysSettled || count === Object.keys(root._v5KeyMap).length)
      return;
    root._v5KeyMap = left;
    root._v5KeysSettled = count === 0;
    root._v5KeysChanged = true;
  }

  // Called whenever plugins.json is known to hold the current states.
  function _removeV5Keys() {
    if (!root._v5KeysSettled || root._v5KeysStoring)
      return;
    root._v5KeysSettled = false;
    root._v5KeysChanged = false;
    root._v5KeyMap = {};
    root.runProcess("RemoveV5Keys", ["rm", "-f", root._v5KeysFile], function (exitCode, out, err) {
      if (exitCode === 0)
        return;
      Logger.w("PluginRegistry", "v5 key map not removed; will retry with the next save:", err.trim());
      root._v5KeysSettled = true;
    });
  }

  function _v5ListFailed(what, done) {
    Logger.e("PluginRegistry", "v5 migration: could not list", what + "; profile left unchanged");
    done();
  }

  function _planV5Migration(shippedIds, settingsFiles, protectedKeys, done) {
    var currentHash = root.generateSourceHash(root.builtinSourceUrl);
    var plan = PluginProfileMigration.planV5({
                                               states: root.pluginStates,
                                               sources: root.pluginSources,
                                               shippedIds: shippedIds,
                                               builtinSourceUrl: root.builtinSourceUrl,
                                               currentHash: currentHash,
                                               pluginSettingsFiles: settingsFiles,
                                               protectedKeys: protectedKeys
                                             });
    var sourcesChanged = JSON.stringify(plan.sources) !== JSON.stringify(root.pluginSources);
    var planned = plan.rekeys.length !== 0 || plan.removals.length !== 0 || plan.dropped.length !== 0 || plan.settingsFileMoves.length !== 0 || sourcesChanged;
    if (!planned && Object.keys(root._v5KeyMap).length === 0) {
      root._v5Pending = false;
      done();
      return;
    }

    // Do not mutate the profile before the owner needed for reference rewrites
    // is ready. A terminal failure leaves this migration pending, not startup.
    root._whenSettingsLoaded(function (ready) {
      if (!ready) {
        Logger.e("PluginRegistry", "v5 migration: settings unavailable; profile left unchanged");
        done();
        return;
      }
      if (planned)
        root._applyV5Migration(plan, currentHash, done);
      else
        root._finishV5(done);
    });
  }

  function _applyV5Migration(plan, currentHash, done) {
    for (var r = 0; r < plan.rekeys.length; r++)
      Logger.i("PluginRegistry", "v5 migration: rekeyed", plan.rekeys[r].from, "->", plan.rekeys[r].to);
    for (var m = 0; m < plan.removals.length; m++)
      Logger.i("PluginRegistry", "v5 migration: removed retired built-in plugin", plan.removals[m]);
    for (var d = 0; d < plan.dropped.length; d++)
      Logger.i("PluginRegistry", "v5 migration: dropped", plan.dropped[d], "(its current key already exists)");
    for (var u = 0; u < plan.unsourced.length; u++)
      Logger.i("PluginRegistry", plan.unsourced[u] + " is a local plugin without a source; it won't receive updates");

    var backupDir = Settings.configDir + "backups/plugins-v5-" + Qt.formatDateTime(new Date(), "yyyyMMdd-HHmmss");
    root._backupV5(plan, backupDir, function (ok) {
      if (!ok) {
        Logger.e("PluginRegistry", "v5 migration: backup failed, profile left unchanged:", backupDir);
        done();
        return;
      }
      const keyMap = PluginProfileMigration.mergeKeyMaps(root._v5KeyMap, PluginProfileMigration.keyMapFor(plan, currentHash));
      root._storeV5Keys(keyMap, function (stored) {
        if (!stored) {
          Logger.e("PluginRegistry", "v5 migration: could not keep the old keys, profile left unchanged");
          done();
          return;
        }
        root._v5KeyMap = keyMap;
        root._moveV5Files(plan, function (ok2, present) {
          if (!ok2) {
            Logger.e("PluginRegistry", "v5 migration: file moves failed; plugins.json left at its loaded version");
            done();
            return;
          }
          // The planner copies an earlier state; these folders hold a plugin now.
          for (const key of present)
            delete plan.states[key].uninstalled;
          root.pluginStates = plan.states;
          root.pluginSources = plan.sources;
          // Any shell that comes next, an older one too, has to find the keys
          // the folders have now, with their data and settings files.
          root._writeRegistry(root._registrySnapshot(), function (error) {
            if (!error) {
              root._finishV5(done);
              return;
            }
            // This session goes on with the new keys, as the folders have them.
            Logger.e("PluginRegistry", "v5 migration: the new plugin keys are not saved; placements left unchanged, will retry next start");
            root.save();
            done();
          });
        });
      });
    });
  }

  // The states use the current keys. The migration is over once the settings
  // that name a moved key are saved too. The key map file stays until these
  // states are on disk as well, and they can only be written after this load.
  // It also stays while plugin data still has to be copied.
  function _finishV5(done) {
    const current = PluginProfileMigration.currentKeyMap(root._v5KeyMap, root.pluginStates, root.generateSourceHash(root.builtinSourceUrl));
    root._restoreV5Data(current.followed, function (restored) {
      root._rewriteSettingsV5(current.map, current.missing, function (saved) {
        if (saved) {
          root._v5Pending = false;
          root._v5KeysSettled = restored && Object.keys(root._v5KeyMap).length !== 0;
        } else {
          Logger.e("PluginRegistry", "v5 migration: saving the placement references failed; will retry next start");
        }
        root.save();
        done();
      });
    });
  }

  // An older shell that moves a key again leaves the plugin's data folder behind:
  // in the folder of the key between, or only in the backup it made of that
  // folder. That backup is newer than the key map file, has the key's name, and
  // is the only newer one with data of this plugin. Anything else, or a folder
  // that can't be read, is reported, not guessed. Data that is there stays, and
  // so do all backups. done(false) when a copy failed, which is worth a retry.
  function _restoreV5Data(followed, done) {
    if (followed.length === 0) {
      done(true);
      return;
    }
    const script = `
      # 0: has files, 1: has none, 2: can't tell
      holds() {
        [ -d "$1" ] && [ ! -L "$1" ] || return 1
        readable "$1" || return 2
        [ -n "$(ls -A "$1")" ]
      }
      readable() { [ -x "$1" ] && ls -A "$1" >/dev/null 2>&1; }
      restore() {
        rm -rf "$2/.restored" && cp -a "$1" "$2/.restored" || return 1
        [ ! -e "$2/data" ] || rmdir "$2/data" || return 1
        mv -T "$2/.restored" "$2/data"
      }
      # Counts the backups with data of plugin $1; sets source, count, unsure.
      search() {
        [ ! -e "$backups" ] || readable "$backups" || unsure=1
        for backup in "$backups"/plugins-v5-*; do
          [ -d "$backup" ] || continue
          if ! readable "$backup" || { [ -d "$backup/plugins" ] && ! readable "$backup/plugins"; }; then unsure=1; continue; fi
          for folder in "$backup"/plugins/*:"$1"; do
            [ -d "$folder" ] || continue
            readable "$folder" || { unsure=1; continue; }
            found=0
            holds "$folder/data" || found=$?
            [ $found != 2 ] || unsure=1
            [ $found = 0 ] || continue
            if [ "$backup" -nt "$keys" ]; then
              source=$folder count=$((count + 1))
            elif [ "\${folder##*/}" = "$between" ]; then
              unsure=1
            fi
          done
        done
      }
      plugins=$1 backups=$2 keys=$3
      shift 3
      while [ $# -ge 2 ]; do
        between=$1 target=$plugins/$2
        shift 2
        [ ! -L "$target/data" ] || continue
        source= count=0 unsure= there=0 left=0
        holds "$target/data" || there=$?
        [ $there != 0 ] || continue
        if [ -d "$plugins/$between" ] && ! readable "$plugins/$between"; then left=2; else holds "$plugins/$between/data" || left=$?; fi
        case $left in
          0) source=$plugins/$between count=1 ;;
          1) search "\${between#*:}" ;;
          2) unsure=1 ;;
        esac
        [ "$count$unsure" != 0 ] || continue
        if [ "$there$count$unsure" != 11 ] || [ "\${source##*/}" != "$between" ] || [ ! -d "$target" ]; then
          outcome=unclear source=$between
        elif [ -f "$target/.versions.json" ] && restore "$source/data" "$target"; then
          outcome=restored
        else
          outcome=failed
          chmod -R u+rwX "$target/.restored" 2>/dev/null
          rm -rf "$target/.restored"
        fi
        printf '%s\t%s\t%s\n' $outcome "\${target##*/}" "$source"
      done`;

    const args = [root.pluginsDir, Settings.configDir + "backups", root._v5KeysFile];
    followed.forEach(entry => args.push(entry.between, entry.target));
    root.runProcess("RestoreV5Data", ["sh", "-c", script, "sh"].concat(args), function (exitCode, out, err) {
      if (exitCode !== 0 || err.trim())
        Logger.e("PluginRegistry", "v5 migration: restoring plugin data:", err.trim());
      let complete = exitCode === 0;
      for (const line of out.split("\n").filter(line => line !== "")) {
        const [outcome, target, detail] = line.split("\t");
        if (outcome === "restored")
          Logger.i("PluginRegistry", "v5 migration: restored the data of", target, "from", detail);
        else if (outcome === "failed") {
          complete = false;
          Logger.e("PluginRegistry", "v5 migration: could not copy the data of", target, "from", detail + "; will retry next start");
        } else
          Logger.w("PluginRegistry", "v5 migration: the data of", target, "was not restored; look for", detail + "/data in", Settings.configDir + "backups/plugins-v5-*/plugins");
      }
      done(complete);
    });
  }

  // Copies every folder and settings file the plan touches into backupDir.
  // Missing items are skipped; any copy error fails the backup.
  function _backupV5(plan, backupDir, done) {
    var pd = root.pluginsDir;
    var sd = Settings.configDir + "settings/plugins";
    var s = "set -e\n";
    s += "mkdir -p " + root._shq(Settings.configDir + "backups") + "\n";
    s += "mkdir " + root._shq(backupDir) + "\n";
    s += "mkdir -p " + root._shq(backupDir + "/plugins") + " " + root._shq(backupDir + "/settings/plugins") + "\n";
    s += "cp -a " + root._shq(root.pluginsFile) + " " + root._shq(backupDir + "/") + "\n";
    var folders = [];
    for (var r = 0; r < plan.rekeys.length; r++)
      folders.push(plan.rekeys[r].from);
    folders = folders.concat(plan.removals, plan.dropped);
    for (var i = 0; i < folders.length; i++) {
      var folder = root._shq(pd + "/" + folders[i]);
      s += "if [ -e " + folder + " ]; then cp -a " + folder + " " + root._shq(backupDir + "/plugins/") + "; fi\n";
    }
    for (var f = 0; f < plan.settingsFileMoves.length; f++) {
      var file = root._shq(sd + "/" + plan.settingsFileMoves[f].from);
      s += "if [ -e " + file + " ]; then cp -a " + file + " " + root._shq(backupDir + "/settings/plugins/") + "; fi\n";
    }
    root.runProcess("BackupPluginsV5", ["sh", "-c", s], function (exitCode, out, err) {
      if (exitCode !== 0)
        Logger.e("PluginRegistry", "v5 backup script failed:", err.trim());
      done(exitCode === 0);
    });
  }

  // Applies the plan's folder and settings-file moves. Rekeyed folders get a
  // fresh shipped copy and what the plugin owns beside it: its data folder and
  // legacy in-dir settings. Both are built in a temp dir and renamed into place
  // as an unfinished move to version folders, which the scan completes; in a
  // flat folder the data would become part of the payload. The old folder leaves
  // its place last and in one rename, so it is either complete or gone. Once it
  // is gone the new folder may hold the only copy of the plugin's own files, and
  // a repeat run leaves that folder alone. A folder that only records an
  // uninstall moves as it is. done(ok, keys of the rekeyed plugins that are there)
  function _moveV5Files(plan, done) {
    var pd = root.pluginsDir;
    var sd = Settings.configDir + "settings/plugins";
    var shipped = root._builtinPluginsDir;
    var s = "set -e\n";
    s += "removed() { grep -q '\"active\": *null' \"$1/.versions.json\" 2>/dev/null; }\n";
    for (var r = 0; r < plan.rekeys.length; r++) {
      var rk = plan.rekeys[r];
      var tmp = root._shq(pd + "/.migrating-" + rk.to);
      var dest = root._shq(pd + "/" + rk.to);
      var old = root._shq(pd + "/" + rk.from);
      var aside = root._shq(pd + "/.migrated-" + rk.from);
      var flat = root._shq(pd + "/.flat-" + rk.to);
      s += "rm -rf " + tmp + " " + aside + "\n";
      s += "if [ -e " + old + " ] || [ ! -e " + dest + " ]; then\n";
      s += "if removed " + old + "; then rm -rf " + dest + " " + flat + "; mv " + old + " " + dest + "; else\n";
      s += "mkdir " + tmp + " " + tmp + "/payload " + tmp + "/own\n";
      s += "cp -r " + root._shq(shipped + "/" + rk.id + "/.") + " " + tmp + "/payload/\n";
      // Legacy in-dir settings: still read when settings/plugins/<key>.json is
      // missing (Service.qml getLegacyPluginSettingsFile fallback), so carry it over.
      s += "if [ -f " + root._shq(pd + "/" + rk.from + "/settings.json") + " ]; then cp -a " + root._shq(pd + "/" + rk.from + "/settings.json") + " " + tmp + "/own/settings.json; fi\n";
      s += "if [ -d " + old + "/data ] && [ ! -L " + old + "/data ]; then cp -a " + old + "/data " + tmp + "/own/; fi\n";
      s += "rm -rf " + dest + " " + flat + "\n";
      s += "mv " + tmp + "/payload " + flat + "\n";
      s += "mv " + tmp + "/own " + dest + "\n";
      s += "if [ -e " + old + " ]; then mv " + old + " " + aside + "; fi\n";
      s += "rm -rf " + aside + " " + tmp + "\n";
      s += "fi\nfi\n";
      s += "removed " + dest + " || printf '%s\\n' " + root._shq(rk.to) + "\n";
    }
    var gone = plan.removals.concat(plan.dropped);
    for (var g = 0; g < gone.length; g++)
      s += "rm -rf " + root._shq(pd + "/" + gone[g]) + "\n";
    for (var f = 0; f < plan.settingsFileMoves.length; f++) {
      var mv = plan.settingsFileMoves[f];
      var from = root._shq(sd + "/" + mv.from);
      var to = root._shq(sd + "/" + mv.to);
      s += "if [ -e " + from + " ] && [ ! -e " + to + " ]; then mv " + from + " " + to + "; fi\n";
    }
    root.runProcess("MigrateV5Files", ["sh", "-c", s], function (exitCode, out, err) {
      if (exitCode !== 0)
        Logger.e("PluginRegistry", "v5 file move script failed:", err.trim());
      done(exitCode === 0, out.split("\n").filter(key => key !== ""));
    });
  }

  // Rewrites the placements and the lock-screen reference that name a rekeyed
  // or dropped key. Only the id changes; instance settings are kept. Settings
  // are written through Settings.data, and only groups that changed are assigned.
  // A missing key has no plugin to lead to; what names it stays as it is.
  // done(true) once none of the references waits to be saved.
  function _rewriteSettingsV5(keyMap, missing, done) {
    if (Object.keys(keyMap).length === 0 && missing.length === 0) {
      done(true);
      return;
    }

    var sections = ["left", "center", "right"];
    var bar = Settings.data.bar.widgets;
    var shortcuts = Settings.data.controlCenter.shortcuts;
    var refs = {
      barWidgets: {
        left: bar.left,
        center: bar.center,
        right: bar.right
      },
      screenOverrides: Settings.data.bar.screenOverrides,
      controlCenterShortcuts: {
        left: shortcuts.left,
        right: shortcuts.right
      },
      monitorWidgets: Settings.data.desktopWidgets.monitorWidgets,
      lockScreenPlugin: Settings.data.general.lockScreenPlugin
    };
    for (const key of missing.filter(key => PluginProfileMigration.referencesKey(refs, key)))
      Logger.w("PluginRegistry", "v5 migration: a placement still names", key + ", whose plugin is gone; left unchanged");
    var rw = PluginProfileMigration.rewriteSettingsReferences(refs, keyMap);

    if (rw.touched.barWidgets) {
      for (var i = 0; i < sections.length; i++)
        Settings.data.bar.widgets[sections[i]] = rw.barWidgets[sections[i]];
    }
    if (rw.touched.screenOverrides)
      Settings.data.bar.screenOverrides = rw.screenOverrides;
    if (rw.touched.controlCenterShortcuts) {
      Settings.data.controlCenter.shortcuts.left = rw.controlCenterShortcuts.left;
      Settings.data.controlCenter.shortcuts.right = rw.controlCenterShortcuts.right;
    }
    if (rw.touched.monitorWidgets)
      Settings.data.desktopWidgets.monitorWidgets = rw.monitorWidgets;
    if (rw.touched.lockScreenPlugin)
      Settings.data.general.lockScreenPlugin = rw.lockScreenPlugin;

    if (rw.touched.barWidgets || rw.touched.screenOverrides || rw.touched.controlCenterShortcuts || rw.touched.monitorWidgets || rw.touched.lockScreenPlugin)
      Logger.i("PluginRegistry", "v5 migration: rewrote placement references to rekeyed plugins");
    // Every reference group, not only what this run rewrote: after a failed save
    // a reload finds the references already current but still unsaved.
    var paths = sections.map(section => ["bar", "widgets", section]);
    paths.push(["bar", "screenOverrides"], ["controlCenter", "shortcuts", "left"], ["controlCenter", "shortcuts", "right"], ["desktopWidgets", "monitorWidgets"], ["general", "lockScreenPlugin"]);
    Settings.saveSelected(paths, function (result) {
      done(result.status === "saved" || result.status === "nothing_to_save");
    });
  }

  // v6 (planned by PluginProfileMigration.planV6): Hot Corners is built into the
  // shell. Every hot-corners install is backed up and removed before the plugin
  // can load; enabled installs hand their corner commands to general.hotCorners.
  // Order: read settings, plan, backup, core corners, plugin folders and files,
  // then plugins.json. A failed backup changes nothing and keeps _v6Pending, so
  // the next start runs it again; every later step is safe to repeat.
  function migrateV6(protectedKeys, done) {
    if (root._loadedVersion >= 6) {
      root._v6Pending = false;
      done();
      return;
    }
    var keys = PluginProfileMigration.hotCornersMigrationKeys(root.pluginStates, protectedKeys);
    if (keys.length === 0) {
      root._v6Pending = false;
      if (!root._v5Pending)
        root.save();
      done();
      return;
    }
    var paths = [];
    keys.forEach(function (key) {
      paths.push(root.getPluginSettingsFile(key), root.getLegacyPluginSettingsFile(key));
    });
    root._readTexts(paths, function (texts, error) {
      if (error) {
        Logger.e("PluginRegistry", "v6 migration: input read failed; plugin left installed:", error);
        done();
        return;
      }
      var settings = {};
      keys.forEach(function (key, index) {
        settings[key] = {
          primary: texts[index * 2],
          legacy: texts[index * 2 + 1]
        };
      });
      root._whenSettingsLoaded(function (ready) {
        if (!ready) {
          Logger.e("PluginRegistry", "v6 migration: settings unavailable; plugin left installed");
          done();
          return;
        }
        root._applyV6(PluginProfileMigration.planV6({
                                                      states: root.pluginStates,
                                                      protectedKeys: protectedKeys,
                                                      settings: settings,
                                                      core: {
                                                        topLeft: Settings.data.general.hotCorners.topLeft,
                                                        topRight: Settings.data.general.hotCorners.topRight,
                                                        bottomLeft: Settings.data.general.hotCorners.bottomLeft,
                                                        bottomRight: Settings.data.general.hotCorners.bottomRight
                                                      }
                                                    }), done);
      });
    });
  }

  function _applyV6(plan, done) {
    for (var w = 0; w < plan.warnings.length; w++)
      Logger.w("PluginRegistry", "v6 migration:", plan.warnings[w]);
    var backupDir = Settings.configDir + "backups/plugins-v6-" + Qt.formatDateTime(new Date(), "yyyyMMdd-HHmmss");
    root._backupV6(plan, backupDir, function (ok) {
      if (!ok) {
        Logger.e("PluginRegistry", "v6 migration: backup failed, profile left unchanged:", backupDir);
        done();
        return;
      }
      var written = [];
      Object.keys(plan.corners).forEach(function (corner) {
        // The backup is asynchronous. Only the current owner value authorizes
        // filling an empty corner; a pre-backup plan cannot overwrite an edit.
        if (Settings.data.general.hotCorners[corner] !== "")
          return;
        Settings.data.general.hotCorners[corner] = plan.corners[corner];
        written.push(["general", "hotCorners", corner]);
        Logger.i("PluginRegistry", "v6 migration: imported the hot-corners plugin's", corner, "command");
      });
      // The imported commands are saved before the plugin's own copy is removed.
      root._saveV6Corners(written, function (saved) {
        if (!saved) {
          Logger.e("PluginRegistry", "v6 migration: saving the imported corners failed; plugin left installed");
          done();
          return;
        }
        root._finishV6(plan, done);
      });
    });
  }

  function _saveV6Corners(paths, done) {
    if (paths.length === 0) {
      done(true);
      return;
    }
    Settings.saveSelected(paths, function (result) {
      done(result.status === "saved");
    });
  }

  function _finishV6(plan, done) {
    root._removeV6Files(plan, function (removed) {
      if (!removed) {
        Logger.e("PluginRegistry", "v6 migration: removing hot-corners files failed; plugins.json left at its loaded version");
        done();
        return;
      }
      var states = Object.assign({}, root.pluginStates);
      plan.removals.forEach(function (key) {
        delete states[key];
        delete root.installedPlugins[key];
        Logger.i("PluginRegistry", "v6 migration: removed the hot-corners plugin (built into the shell):", key);
      });
      root.pluginStates = states;
      root._v6Pending = false;
      root.save();
      done();
    });
  }

  // Only confirmed absence gives null. A read failure cannot authorize removal
  // or fallback to a different settings source.
  function _readTexts(paths, done) {
    var texts = [];
    var script = "import os, sys\ntry:\n with open(sys.argv[1], encoding='utf-8') as f: sys.stdout.write(f.read())\nexcept FileNotFoundError:\n sys.exit(3 if not os.path.lexists(sys.argv[1]) else 1)\n";
    function next() {
      if (texts.length === paths.length) {
        done(texts);
        return;
      }
      root.runProcess("ReadMigrationInput", ["python3", "-c", script, paths[texts.length]], function (exitCode, out) {
        if (exitCode !== 0 && exitCode !== 3) {
          done(null, paths[texts.length]);
          return;
        }
        texts.push(exitCode === 0 ? out : null);
        next();
      });
    }
    next();
  }

  // Copies plugins.json and every folder and settings file the plan removes into
  // backupDir. Missing items are skipped; any copy error fails the backup.
  function _backupV6(plan, backupDir, done) {
    var s = "set -e\n";
    s += "mkdir -p " + root._shq(Settings.configDir + "backups") + "\n";
    s += "mkdir " + root._shq(backupDir) + "\n";
    s += "mkdir -p " + root._shq(backupDir + "/plugins") + " " + root._shq(backupDir + "/settings/plugins") + "\n";
    s += "cp -a " + root._shq(root.pluginsFile) + " " + root._shq(backupDir + "/") + "\n";
    plan.removals.forEach(function (key) {
      var folder = root._shq(root.pluginsDir + "/" + key);
      s += "if [ -e " + folder + " ]; then cp -a " + folder + " " + root._shq(backupDir + "/plugins/") + "; fi\n";
    });
    plan.files.forEach(function (name) {
      var file = root._shq(Settings.configDir + name);
      s += "if [ -e " + file + " ]; then cp -a " + file + " " + root._shq(backupDir + "/settings/plugins/") + "; fi\n";
    });
    root.runProcess("BackupPluginsV6", ["sh", "-c", s], function (exitCode, out, err) {
      if (exitCode !== 0)
        Logger.e("PluginRegistry", "v6 backup script failed:", err.trim());
      done(exitCode === 0);
    });
  }

  function _removeV6Files(plan, done) {
    var s = "set -e\n";
    plan.removals.forEach(function (key) {
      s += "rm -rf " + root._shq(root.pluginsDir + "/" + key) + "\n";
    });
    plan.files.forEach(function (name) {
      s += "rm -f " + root._shq(Settings.configDir + name) + "\n";
    });
    root.runProcess("RemoveHotCornersPlugin", ["sh", "-c", s], function (exitCode, out, err) {
      if (exitCode !== 0)
        Logger.e("PluginRegistry", "v6 removal script failed:", err.trim());
      done(exitCode === 0);
    });
  }

  // A wait has two terminal outcomes. Every caller must keep its migration
  // pending on failure and allow plugin startup to continue.
  function _whenSettingsLoaded(callback) {
    function outcome() {
      if (Settings.isLoaded)
        return true;
      if (Settings.store.status === ConfigStore.Error)
        return false;
      return null;
    }
    var ready = outcome();
    if (ready !== null) {
      callback(ready);
      return;
    }
    function changed() {
      var ready = outcome();
      if (ready === null)
        return;
      Settings.settingsLoaded.disconnect(changed);
      Settings.store.statusChanged.disconnect(changed);
      callback(ready);
    }
    Settings.settingsLoaded.connect(changed);
    Settings.store.statusChanged.connect(changed);
  }

  // Runs a command and hands back its exit code and output, always once. A
  // command that can't start or crashes has the exit code -1.
  function runProcess(name, command, done) {
    OwnedProcess.run(root, command, null, function (result) {
      if (!OwnedProcess.ranToEnd(result))
        Logger.e("PluginRegistry", name + ":", result.error);
      done(OwnedProcess.exitCode(result), result.stdout, result.stderr);
    });
  }

  // Single-quotes a value for sh.
  function _shq(text) {
    return "'" + String(text).replace(/'/g, "'\\''") + "'";
  }

  // Ensure plugins directory exists
  function ensurePluginsDirectory() {
    const build = () => Qt.createQmlObject(`
      import QtQuick
      import Quickshell.Io
      Process {
        command: ["mkdir", "-p", "${root.pluginsDir}"]
      }
    `, root, "MkdirPlugins");

    OwnedProcess.runBuilt(build, function (result) {
      if (result.success) {
        Logger.d("PluginRegistry", "Plugins directory ensured:", root.pluginsDir);
      } else {
        Logger.e("PluginRegistry", "Failed to create plugins directory");
      }
    });
  }

  // For a step that couldn't start or crashed; one that ran has a result to use.
  // Startup goes on without a seeded profile. The profile file decides what is
  // loaded; while there is none, the next start sets it up again.
  function _bootstrapFailed(step, result) {
    Logger.e("PluginRegistry", "Could not set up the plugin profile:", step, "failed:", result.error);
    pluginsFileView.path = root.pluginsFile;
  }

  // Bootstrap bundled plugins on first run — copies from system dir to user config
  // and writes seeded plugins.json with composite keys (hash:id) for all bundled plugins.
  function bootstrap() {
    const buildProbe = () => Qt.createQmlObject(`
      import QtQuick
      import Quickshell.Io
      Process {
        command: ["sh", "-c", "test -f '${root.pluginsFile}' && echo EXISTS || echo MISSING"]
        stdout: StdioCollector {}
      }
    `, root, "BootstrapProbe");

    OwnedProcess.runBuilt(buildProbe, function (probe) {
      // It ends with 0 for a missing profile too.
      if (!OwnedProcess.ranToEnd(probe)) {
        root._bootstrapFailed("looking for the profile", probe);
        return;
      }
      if (!probe.success)
        Logger.w("PluginRegistry", "Looking for the plugin profile ended with exit code", OwnedProcess.exitCode(probe));
      if (probe.stdout.trim() === "EXISTS") {
        Logger.d("PluginRegistry", "Plugins file exists, skipping bootstrap");
        pluginsFileView.path = root.pluginsFile;
        return;
      }

      Logger.i("PluginRegistry", "First run — bootstrapping bundled plugins");

      var sourceUrl = root.builtinSourceUrl;

      // Discover bundled plugins by scanning Plugins/ for manifests — no
      // hardcoded list; each plugin declares itself and its default state.
      var pluginsRoot = root._builtinPluginsDir;
      const buildScan = () => Qt.createQmlObject(`
        import QtQuick
        import Quickshell.Io
        Process {
          command: ["sh", "-c", "find '${pluginsRoot}' -mindepth 2 -maxdepth 2 -name manifest.json -type f"]
          stdout: StdioCollector {}
        }
      `, root, "ScanBundled");

      OwnedProcess.runBuilt(buildScan, function (scan) {
        if (!OwnedProcess.ranToEnd(scan)) {
          root._bootstrapFailed("listing the bundled plugins", scan);
          return;
        }
        if (!scan.success)
          Logger.w("PluginRegistry", "The list of bundled plugins may be incomplete: exit code", OwnedProcess.exitCode(scan), "for", pluginsRoot);
        var out = scan.stdout.trim();
        var paths = out ? out.split("\n") : [];
        root._readBundledManifests(paths, sourceUrl);
      });
    });
  }

  // Read each bundled manifest.json (cat → JSON.parse), collecting
  // {dirName, id, defaultEnabled}, then materialize all in parallel.
  function _readBundledManifests(paths, sourceUrl) {
    var manifests = [];
    // A read that can't start settles before the next one is asked for.
    var pending = paths.length;
    var failed = null;

    if (paths.length === 0) {
      root._materializeBundled(manifests, sourceUrl);
      return;
    }

    for (var i = 0; i < paths.length; i++) {
      const manifestPath = paths[i];
      const build = () => Qt.createQmlObject(`
        import QtQuick
        import Quickshell.Io
        Process {
          command: ["cat", "${manifestPath}"]
          stdout: StdioCollector {}
        }
      `, root, "ReadManifest_" + i);

      OwnedProcess.runBuilt(build, function (result) {
        if (!OwnedProcess.ranToEnd(result))
          failed = result;
        else if (result.success)
          root._addBundledManifest(manifests, manifestPath, result.stdout);
        else
          Logger.w("PluginRegistry", "Skipping a bundled plugin, its manifest can't be read:", manifestPath);
        if (--pending > 0)
          return;
        if (failed)
          root._bootstrapFailed("reading the bundled plugins", failed);
        else
          root._materializeBundled(manifests, sourceUrl);
      });
    }
  }

  function _addBundledManifest(manifests, path, text) {
    try {
      var m = JSON.parse(text);
      if (m && m.id) {
        var dirName = path.split("/").slice(-2)[0];
        manifests.push({
                         "id": dirName,
                         "manifestId": m.id,
                         "defaultEnabled": (m.defaultEnabled === undefined) ? false : !!m.defaultEnabled
                       });
      }
    } catch (e) {
      Logger.w("PluginRegistry", "Malformed bundled manifest:", path, e);
    }
  }

  // Materialize each discovered plugin dir into the user plugins area,
  // then write the seed JSON with per-plugin default states.
  function _materializeBundled(manifests, sourceUrl) {
    var states = [];
    var pending = manifests.length;
    if (!pending) {
      root.writeSeedJson(sourceUrl, states);
      return;
    }
    manifests.forEach(function (entry) {
      var key = root.generateCompositeKey(entry.manifestId, sourceUrl);
      root._runInstallStore(["seed", key, sourceUrl], function (result, error) {
        if (!error) {
          states.push({
                        id: entry.manifestId,
                        enabled: entry.defaultEnabled
                      });
        }
        if (--pending === 0)
          root.writeSeedJson(sourceUrl, states);
      });
    });
  }

  // Write seeded plugins.json with composite keys for bundled plugins.
  // Written via a process (not FileView) so write completion is deterministic:
  // the real FileView's path is only assigned once the seed is fully on disk.
  // Previously the temp FileView wrote asynchronously while the main FileView
  // immediately tried to load the same path — a race that left plugins.json
  // unread on first run, so the scanner defaulted all bundled plugins to
  // enabled:false and no sources were listed.
  // Note: seed JSON is ASCII-safe (hex hash, file:// URL, plain keys), so
  // Qt.btoa is safe here.
  function writeSeedJson(sourceUrl, states) {
    var seed = {
      "version": root.currentVersion,
      "sources": [
        {
          "enabled": true,
          "name": "Built-in",
          "url": sourceUrl
        },
        {
          "enabled": true,
          "name": "Atmosphera Plugins",
          "url": root.officialSourceUrl
        }
      ],
      "states": ({})
    };
    for (var i = 0; i < states.length; i++) {
      seed.states[root.generateCompositeKey(states[i].id, sourceUrl)] = {
        "enabled": !!states[i].enabled,
        "sourceUrl": sourceUrl
      };
    }

    var b64 = Qt.btoa(JSON.stringify(seed));
    const build = () => Qt.createQmlObject(`
      import QtQuick
      import Quickshell.Io
      Process {
        command: ["sh", "-c", "echo '${b64}' | base64 -d > '${root.pluginsFile}'"]
      }
    `, root, "SeedPluginsWriter");

    OwnedProcess.runBuilt(build, function (result) {
      if (result.success) {
        Logger.i("PluginRegistry", "Seeded plugins.json with bundled defaults");
      } else {
        Logger.e("PluginRegistry", "Failed to write seed plugins.json, exit:", OwnedProcess.exitCode(result));
      }
      // Write outcome is final (success or failure) — safe to hand to FileView now.
      pluginsFileView.path = root.pluginsFile;
    });
  }

  // The storage process owns on-disk selection. Runtime callers publish its
  // receipt instead of discovering a load path independently.
  function _logStoreOperation(level, message) {
    if (level === "error")
      Logger.e("PluginStore", message);
    else if (level === "warning")
      Logger.w("PluginStore", message);
    else
      Logger.i("PluginStore", message);
  }

  function beginStoreOperation(kind, pluginId) {
    return OperationReporter.begin(kind, pluginId, root._logStoreOperation);
  }

  function beginSourceStoreOperation(kind, url) {
    return root.beginStoreOperation(kind, root.sourceReportId(url));
  }

  function fetchSourceCatalog(url, callback) {
    const report = root.beginSourceStoreOperation("catalog", url);
    root._runInstallStore(["catalog-source", url], function (value, error, outcome) {
      OperationReporter.report(report, outcome);
      callback(value?.catalog ?? null, error, value?.snapshot ?? null);
    }, report);
  }

  function stagePluginSource(url, snapshot, pluginKeys, callback, report) {
    root._runInstallStore(["stage-source", JSON.stringify(snapshot || url || "")].concat(pluginKeys), function (value, error, outcome) {
      callback(value?.rows ?? null, error, outcome);
    }, report);
  }

  function _runInstallStore(args, callback, operation = null, input = null) {
    const report = operation || root.beginStoreOperation(args[0], args[1] || "");
    var command = ["python3", Quickshell.shellPath("Scripts/python/plugin-install-store.py"), args[0], root.pluginsDir].concat(args.slice(1));
    OwnedProcess.run(root, command, input, function (result) {
      const outcome = StoreOutcome.classifyProcessResult(args[0], result, args.slice(1));
      if (operation)
        report.outcomes.push(outcome);
      else
        OperationReporter.report(report, outcome);
      callback(outcome.ok ? outcome.value : null, outcome.ok ? null : outcome, outcome);
    });
  }

  function _manifestForKey(manifest, key) {
    return Object.assign({}, manifest, {
                           compositeKey: key
                         });
  }

  function scanPluginFolder(callback) {
    const generation = ++root._scanGeneration;
    var builtinKeys = Object.keys(root.pluginStates).filter(key => root.getPluginSourceUrl(key) === root.builtinSourceUrl);
    // If v7 could not publish, cold scan must not move flat copies or collect
    // prior versions that can still hold the selected wallpaper bytes.
    const shipped = root.generateCompositeKey("atmosphera-wallpapers", root.builtinSourceUrl);
    const plan = root._v7Pending ? PluginProfileMigration.planWallpaperCutover(root.pluginStates, root.builtinSourceUrl, shipped) : null;
    const preserved = new Set(root._preservedWallpaperPacks.concat(plan ? plan.replace.concat(plan.preserve) : []));
    const preservedKeys = [...preserved].map(key => "--preserve=" + key);
    const retiredKeys = Object.keys(root.pluginStates).filter(key => root.pluginStates[key].retiredWallpaperPack === true).map(key => "--retired=" + key);
    root._runInstallStore([root._initialPluginScan ? "bootstrap" : "scan", root._builtinPluginsDir].concat(builtinKeys, preservedKeys, retiredKeys), function (rows, error) {
      const current = !error && generation === root._scanGeneration;
      if (current) {
        root._initialPluginScan = false;
        var installed = {};
        var unsupported = Object.create(null);
        var previous = {};
        var pending = {};
        for (var key in rows) {
          if (!rows[key].manifest) {
            if (rows[key].cleanupPending)
              pending[key] = true;
            if (root.pluginStates[key])
              root.pluginStates[key].uninstalled = true;
            continue;
          }
          installed[key] = root._manifestForKey(rows[key].manifest, key);
          if (rows[key].unsupported === "legacy-wallpaper-pack") {
            unsupported[key] = {
              messageKey: "panels.plugins.store-legacy-wallpaper-pack",
              params: {}
            };
            continue;
          }
          previous[key] = rows[key].previous;
          // A pending migration can stage these payloads before it owns a
          // durable state. Scanning must not turn that absence into a choice.
          if (!root.pluginStates[key] && !root._awaitsWallpaperSeedState(key))
            root.pluginStates[key] = {
              enabled: false
            };
          if (root.pluginStates[key])
            delete root.pluginStates[key].uninstalled;
        }
        root._pendingDataCleanup = pending;
        root.previousVersions = previous;
        root.unsupportedPlugins = unsupported;
        root.installedPlugins = installed;
        root._retirePlugins(installed);
        for (const key of Object.keys(root._pluginWorkingCopies)) {
          if (!root.isPluginDownloaded(key))
            root.selectPluginWorkingCopy(key, "");
        }
        root.pluginsChanged();
      }
      if (callback)
        callback(current);
    });
  }

  function save() {
    root._registryWritePending = true;
    root._saveV5Keys();
    Qt.callLater(root._pumpRegistry);
  }

  function _retirePlugins(installed) {
    const eligible = {};
    for (const key of Object.keys(installed)) {
      if (!root.unsupportedPlugins[key])
        eligible[key] = installed[key];
    }
    const plan = PluginRetirement.collectCandidates(eligible, root.pluginStates, root._retiredPlugins, root._retirementPluginId);
    if (plan.disabled)
      root.save();
    if (root._retiringPlugins || !plan.candidates.size)
      return;
    root._retiringPlugins = true;
    root._whenSettingsLoaded(function readRetirementSettings(ready) {
      root._readRetirementSettings(ready, plan.candidates);
    });
  }

  function _readRetirementSettings(ready, candidates) {
    if (!ready) {
      root._retiringPlugins = false;
      return;
    }
    // Keep the existing durable receipt so earlier migrations do not repeat.
    const seen = Settings.data.wallpaper.retiredPlugins.slice();
    const plan = PluginRetirement.readPlan(candidates, seen, root._retiredPlugins, root.getPluginSettingsFile, root.getLegacyPluginSettingsFile);
    root._readTexts(plan.files, function settleRetirementRead(texts, error) {
      root._finishRetirement(plan.pending, seen, texts, error);
    });
  }

  function _reportRetirementMigrationError(key, exception) {
    Logger.e("PluginRegistry", "Plugin retirement: could not migrate", key, exception);
  }

  function _finishRetirement(pending, seen, texts, error) {
    if (error || pending.length === 0) {
      root._retiringPlugins = false;
      if (error)
        Logger.e("PluginRegistry", "Plugin retirement: could not read", error);
      return;
    }
    const {
      changes,
      notices
    } = PluginRetirement.migrationPlan(pending, seen, texts, root._retiredPlugins, Settings.data.wallpaper.carousel, root._reportRetirementMigrationError);
    if (!notices.length) {
      root._retiringPlugins = false;
      return;
    }
    // Save the receipt in the same settings section as the migrated tuning.
    changes.push(["retiredPlugins", seen]);
    const wallpaper = Settings.data.wallpaper;
    function read(path) {
      return Settings.getPathValue(wallpaper, path);
    }
    function write(path, value) {
      Settings.setPathValue(wallpaper, path, value, "wallpaper");
    }
    const previous = changes.map(([path]) => read(path));
    for (const [path, value] of changes)
      write(path, value);
    Settings.saveSelected(changes.map(([path]) => ["wallpaper", ...path.split(".")]), function settleRetirementSave(result) {
      root._retiringPlugins = false;
      if (PluginRetirement.finishSave(result.status, changes, previous, read, write)) {
        root.pluginsRetired(notices);
      } else {
        Logger.e("PluginRegistry", "Plugin retirement: could not save settings");
      }
    });
  }

  // Enable/disable a plugin
  function setPluginEnabled(pluginId, enabled) {
    if (enabled && root.isRetired(pluginId))
      return;
    if (!root.installedPlugins[pluginId]) {
      Logger.w("PluginRegistry", "Cannot set state for non-existent plugin:", pluginId);
      return;
    }

    var states = Object.assign({}, root.pluginStates);
    states[pluginId] = Object.assign({}, states[pluginId], {
                                       enabled: enabled
                                     });
    root.pluginStates = states;

    save();
    root.pluginsChanged();
    Logger.i("PluginRegistry", "Plugin", pluginId, enabled ? "enabled" : "disabled");
  }

  // Check if plugin is enabled
  function isPluginEnabled(pluginId) {
    return !root.unsupportedPlugins[pluginId] && !root.isRetired(pluginId) && (root.pluginStates[pluginId]?.enabled || false);
  }

  // Check if plugin is downloaded/installed
  function isPluginDownloaded(pluginId) {
    return Object.prototype.hasOwnProperty.call(root.installedPlugins, pluginId);
  }

  // Get plugin manifest from cache
  function getPluginManifest(pluginId) {
    return root.installedPlugins[pluginId] || null;
  }

  // Get ALL installed plugin IDs (discovered from disk)
  function getAllInstalledPluginIds() {
    return Object.keys(root.installedPlugins);
  }

  function getPendingPluginUninstalls() {
    return Object.keys(root._pendingDataCleanup);
  }

  // Get enabled plugin IDs only
  function getEnabledPluginIds() {
    return Object.keys(root.pluginStates).filter(function (id) {
      return root.isPluginEnabled(id) && root.pluginStates[id].uninstalled !== true;
    });
  }

  function publishInstall(pluginId, receipt, sourceUrl) {
    // Invalidate scans started before the transaction completed.
    ++root._scanGeneration;
    var installed = Object.assign({}, root.installedPlugins);
    var previous = Object.assign({}, root.previousVersions);
    var pending = Object.assign({}, root._pendingDataCleanup);
    if (receipt.cleanupPending)
      pending[pluginId] = true;
    else
      delete pending[pluginId];
    if (receipt.manifest) {
      installed[pluginId] = root._manifestForKey(receipt.manifest, pluginId);
      previous[pluginId] = receipt.previous;
      if (!root.pluginStates[pluginId])
        root.pluginStates[pluginId] = {
          enabled: false
        };
      if (sourceUrl !== undefined)
        root.pluginStates[pluginId].sourceUrl = root._canonicalSourceUrl(sourceUrl) || null;
      delete root.pluginStates[pluginId].uninstalled;
    } else {
      delete installed[pluginId];
      delete previous[pluginId];
      root.selectPluginWorkingCopy(pluginId, "");
      if (root.pluginStates[pluginId]) {
        root.pluginStates[pluginId].uninstalled = true;
        root._forgetV5Plugin(pluginId);
      }
    }
    root._pendingDataCleanup = pending;
    root.previousVersions = previous;
    root.installedPlugins = installed;
    root.save();
    root.pluginsChanged();
  }

  // Remove plugin state (call after deleting plugin folder)
  function removePluginState(pluginId) {
    delete root.pluginStates[pluginId];
    delete root.installedPlugins[pluginId];
    root.selectPluginWorkingCopy(pluginId, "");
    save();
    root.pluginsChanged();
    Logger.i("PluginRegistry", "Removed plugin state:", pluginId);
  }

  // Add a plugin source
  function addPluginSource(name, url) {
    url = root._canonicalSourceUrl(url);
    for (var i = 0; i < root.pluginSources.length; i++) {
      if (root.pluginSources[i].url === url) {
        Logger.w("PluginRegistry", "Source already exists:", root.sourceReportId(url));
        return false;
      }
    }

    // Create a new array to trigger property change notification
    var newSources = root.pluginSources.slice();
    newSources.push({
                      name: name,
                      url: url,
                      enabled: true
                    });
    root.pluginSources = newSources;
    save();
    Logger.i("PluginRegistry", "Added plugin source:", name);
    return true;
  }

  // Remove a plugin source
  function removePluginSource(url) {
    url = root._canonicalSourceUrl(url);
    var newSources = [];
    for (var i = 0; i < root.pluginSources.length; i++) {
      if (root.pluginSources[i].url !== url) {
        newSources.push(root.pluginSources[i]);
      }
    }

    if (newSources.length === root.pluginSources.length) {
      Logger.w("PluginRegistry", "Source not found:", root.sourceReportId(url));
      return false;
    }

    root.pluginSources = newSources;
    save();
    Logger.i("PluginRegistry", "Removed plugin source:", root.sourceReportId(url));
    return true;
  }

  // Edit a plugin source (identify by oldUrl, update name and url)
  function editPluginSource(oldUrl, name, url) {
    oldUrl = root._canonicalSourceUrl(oldUrl);
    url = root._canonicalSourceUrl(url);
    if (oldUrl !== url && root.pluginSources.some(source => source.url === url)) {
      Logger.w("PluginRegistry", "Source already exists:", root.sourceReportId(url));
      return false;
    }
    var newSources = [];
    var found = false;
    for (var i = 0; i < root.pluginSources.length; i++) {
      if (root.pluginSources[i].url === oldUrl) {
        newSources.push(Object.assign({}, root.pluginSources[i], {
                                        name: name,
                                        url: url
                                      }));
        found = true;
      } else {
        newSources.push(root.pluginSources[i]);
      }
    }
    if (!found) {
      Logger.w("PluginRegistry", "Source not found:", oldUrl);
      return false;
    }
    root.pluginSources = newSources;
    save();
    Logger.i("PluginRegistry", "Edited plugin source:", name, root.sourceReportId(url));
    return true;
  }

  // Set source enabled/disabled state
  function setSourceEnabled(url, enabled) {
    url = root._canonicalSourceUrl(url);
    var newSources = [];
    var found = false;
    for (var i = 0; i < root.pluginSources.length; i++) {
      if (root.pluginSources[i].url === url) {
        newSources.push(Object.assign({}, root.pluginSources[i], {
                                        enabled: enabled
                                      }));
        found = true;
      } else {
        newSources.push(root.pluginSources[i]);
      }
    }

    if (!found) {
      Logger.w("PluginRegistry", "Source not found:", root.sourceReportId(url));
      return false;
    }

    root.pluginSources = newSources;
    save();
    Logger.i("PluginRegistry", "Source", root.sourceReportId(url), enabled ? "enabled" : "disabled");
    return true;
  }

  // Check if source is enabled
  function isSourceEnabled(url) {
    url = root._canonicalSourceUrl(url);
    for (var i = 0; i < root.pluginSources.length; i++) {
      if (root.pluginSources[i].url === url) {
        return root.pluginSources[i].enabled !== false; // Default to true if not set
      }
    }
    return false;
  }

  // Get enabled sources only
  function getEnabledSources() {
    var enabledSources = [];
    for (var i = 0; i < root.pluginSources.length; i++) {
      if (root.pluginSources[i].enabled !== false) {
        enabledSources.push(root.pluginSources[i]);
      }
    }
    return enabledSources;
  }

  // The install store remains the authority for the selected version and manifest.
  function getInstalledPluginDir(pluginId) {
    const manifest = root.getPluginManifest(pluginId);
    return manifest ? InstallDirectory.versionDirectory(root.pluginsDir, pluginId, manifest.version) : "";
  }

  function getPluginDataDir(pluginId) {
    return root.pluginsDir + "/" + pluginId + "/data";
  }

  function pluginWorkingCopy(pluginId) {
    return root.workingCopySelection(pluginId)?.dir || "";
  }

  function workingCopySelection(pluginId) {
    return root._pluginWorkingCopies[pluginId] || null;
  }

  function ownedWorkingCopyTargets(owner) {
    return Object.keys(root._pluginWorkingCopies).filter(key => root._pluginWorkingCopies[key].owner === owner);
  }

  function validatePluginWorkingCopy(pluginId, dir) {
    const installed = root.isPluginDownloaded(pluginId) ? root.getPluginManifest(pluginId) : null;
    if (!installed || typeof dir !== "string" || !dir.startsWith("/")) {
      Logger.w("PluginRegistry", "Rejected working copy for", pluginId, "- expected an installed plugin and an absolute directory");
      return "";
    }
    dir = dir.replace(/\/+$/, "") || "/";
    let manifest = null;
    // Discard the previous read, so a missing file cannot reuse its contents.
    workingCopyManifest.path = "";
    workingCopyManifest.path = dir + "/manifest.json";
    try {
      manifest = JSON.parse(workingCopyManifest.text());
    } catch (error) {
      // Missing, unreadable or invalid JSON; report once below.
    }
    if (manifest?.id !== installed.id) {
      Logger.w("PluginRegistry", "Rejected working copy for", pluginId, "- missing manifest or mismatched id:", dir);
      return "";
    }
    return dir;
  }

  function selectPluginWorkingCopy(pluginId, dir, owner = "") {
    const current = root.workingCopySelection(pluginId);
    if (dir ? current?.dir === dir && current.owner === owner : !current)
      return;
    const copies = Object.assign(Object.create(null), root._pluginWorkingCopies);
    if (dir)
      copies[pluginId] = {
        dir,
        owner
      };
    else
    delete copies[pluginId];
    root._pluginWorkingCopies = copies;
  }

  // The serving directory is independent of the installed version directory.
  function getPluginDir(pluginId) {
    return root.pluginWorkingCopy(pluginId) || root.getInstalledPluginDir(pluginId);
  }

  // Location for Qt to load a plugin file by its name. Installed versions and
  // working copies are the same to it.
  function pluginFileUrl(pluginId, relPath, pluginDir) {
    return EntryPath.fileUrl(root.pluginFilePath(pluginId, relPath, pluginDir));
  }

  // The same two for the value of a manifest entry point, which can carry a
  // URL query after the file name.
  function pluginEntryUrl(pluginId, entry, pluginDir) {
    return EntryPath.url(pluginDir === undefined ? root.getPluginDir(pluginId) : pluginDir, entry);
  }

  function pluginEntryPath(pluginId, entry, pluginDir) {
    return EntryPath.filePath(pluginDir === undefined ? root.getPluginDir(pluginId) : pluginDir, entry);
  }

  // Location for shell readers (FileView, processes, and other filesystem APIs).
  function pluginFilePath(pluginId, relPath, pluginDir) {
    const dir = pluginDir === undefined ? root.getPluginDir(pluginId) : pluginDir;
    return dir + "/" + relPath;
  }

  function pluginPathForUrl(url) {
    return EntryPath.pathForUrl(url);
  }

  // Get plugin settings file path (user-owned area: survives plugin
  // uninstall/reinstall, which wipes only the plugin's code dir)
  function getPluginSettingsFile(pluginId) {
    return Settings.configDir + "settings/plugins/" + pluginId + ".json";
  }

  // Plugin shared state file (plugin api `state`, see Service.saveState)
  function getPluginStateFile(pluginId) {
    return Settings.stateDir + "plugins/" + pluginId + "/state.json";
  }

  // Legacy per-plugin settings location (inside the plugin dir); read-only
  // fallback for users upgrading from before the path move.
  function getLegacyPluginSettingsFile(pluginId) {
    return root.pluginsDir + "/" + pluginId + "/settings.json";
  }

  // Validate manifest
  function validateManifest(manifest) {
    if (!manifest) {
      return {
        valid: false,
        error: "Manifest is null or undefined"
      };
    }

    var required = ["id", "name", "version", "author", "description"];
    for (var i = 0; i < required.length; i++) {
      if (!manifest[required[i]]) {
        return {
          valid: false,
          error: "Missing required field: " + required[i]
        };
      }
    }

    // TODO: rename "entryPoints" to "capabilities"
    if (!manifest.entryPoints) {
      return {
        valid: false,
        error: "Missing 'entryPoints' field"
      };
    }

    // Check version format (simple x.y.z check)
    var versionRegex = /^\d+\.\d+\.\d+$/;
    if (!versionRegex.test(manifest.version)) {
      return {
        valid: false,
        error: "Invalid version format (must be x.y.z)"
      };
    }

    return {
      valid: true,
      error: null
    };
  }
}
