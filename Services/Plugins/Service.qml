pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import "../../Helpers/SettingsListCommands.js" as Lists
import "../../Helpers/TranslationInterpolation.js" as TranslationInterpolation
import "../../Helpers/WallpaperOutput.js" as WallpaperOutput
import "PluginLifecycle.js" as Lifecycle
import "PluginLoadReceipt.js" as Receipts
import "PluginOperationReporter.js" as OperationReporter
import "PluginRetirement.js" as PluginRetirement
import "PluginSettingsRead.js" as SettingsRead
import "PluginSettingsSnapshot.js" as SettingsSnapshot
import "PluginShellRequests.js" as ShellRequests
import "PluginViewLayout.js" as ViewLayout
import qs.Commons
import qs.Modules.FileChooser
import qs.Modules.Panels.Settings
import qs.Services
import qs.Services.Plugins
import qs.Services.Theming
import qs.Services.UI

Singleton {
  id: root

  readonly property PluginThemeSource.Values nativeTheme: nativeThemeAdapter.theme
  readonly property string _retiredRouteMode: "warn" // Switch to "enforce" in 0.15.

  NativePluginTheme {
    id: nativeThemeAdapter
  }

  signal pluginLoaded(string pluginId)
  signal pluginLifecycleChanged(string pluginId)
  property var _lifecycle: Object.freeze(Object.create(null))
  property int _lastRuntimeGeneration: 0
  property var _translationRequests: Object.create(null)
  readonly property var loadedPlugins: Lifecycle.loadedView(_lifecycle)

  function lifecycleFor(pluginId) {
    return _lifecycle[pluginId] ?? Lifecycle.absent;
  }

  function readyPluginRecords() {
    return Object.entries(_lifecycle).filter(([_key, record]) => record.phase === "ready");
  }

  function isPluginCurrent(pluginId, generation) {
    return Lifecycle.isCurrent(lifecycleFor(pluginId), generation);
  }

  function _transitionLifecycle(pluginId, event) {
    const previous = lifecycleFor(pluginId);
    const next = Lifecycle.transition(previous, event);
    if (!next)
      return null;
    _lifecycle = Object.freeze(Object.assign(Object.create(null), _lifecycle, {
                                               [pluginId]: next
                                             }));
    // Providers have a persistent consumer even before the launcher opens.
    if (previous.selections?.launcherProvider || next.selections?.launcherProvider)
      LauncherProviderRegistry.syncLifecycle(pluginId);
    root.pluginLifecycleChanged(pluginId);
    return next;
  }

  function _beginRuntime(pluginId) {
    return _transitionLifecycle(pluginId, {
                                  type: "begin",
                                  generation: ++_lastRuntimeGeneration
                                });
  }
  signal placementPolicyInputsChanged
  signal pluginUnloaded(string pluginId)
  signal pluginPresentationInvalidated(string pluginId)
  signal pluginEnabled(string pluginId)
  signal pluginDisabled(string pluginId)
  signal pluginReloaded(string pluginId)
  signal availablePluginsUpdated
  signal allPluginsLoaded
  signal pluginSettingsCompleted(string pluginId, var result)
  signal pluginSaveCoverageChanged
  signal pluginSurfacesChanged

  property var _settingsOwners: Object.create(null)
  property var _pluginEntries: Object.create(null)
  property var _retiringPlugins: Object.create(null)
  property var _pluginLoads: Object.create(null)
  property var _pluginLoadGenerations: Object.create(null)
  property var _pluginSaveFailures: []
  property var _pluginSaveStores: []
  property int _pluginSaveSequence: 0
  property var _pluginReplacements: Object.create(null)
  property int _workingCopyRequestSequence: 0

  readonly property PluginSurfaceRegistry _surfaceRegistry: PluginSurfaceRegistry {
    on_RowsChanged: root.pluginSurfacesChanged()
  }

  function pluginSurfaces(pluginId, previewOwner = null) {
    return _surfaceRegistry.pluginSurfaces(pluginId, previewOwner);
  }

  function requestSettingsSnapshot(pluginKey, placementOrNull, callback) {
    if (typeof callback !== "function")
      return;
    function deliver(status, settings = null) {
      callback({
                 status,
                 settings
               });
    }
    if (typeof pluginKey !== "string" || !Registry.isPluginDownloaded(pluginKey) || (placementOrNull !== null && !SettingsSnapshot.barObservation(placementOrNull))) {
      Qt.callLater(deliver, "unavailable");
      return;
    }
    const installed = Registry.getPluginManifest(pluginKey);
    const directory = Registry.getPluginDir(pluginKey);
    const lifecycle = lifecycleFor(pluginKey);
    const api = lifecycle.api;
    const ownerAtRequest = _settingsOwners[pluginKey];
    function current(owner) {
      const now = root.lifecycleFor(pluginKey);
      return Registry.getPluginManifest(pluginKey) === installed && Registry.getPluginDir(pluginKey) === directory && now.generation === lifecycle.generation && now.api === api && !root._retiringPlugins[pluginKey] && (!owner || (root._settingsOwners[pluginKey] === owner && !owner.closed && owner.pluginDirectory === directory && (!ownerAtRequest || owner
                                                                                                                                                                                                                                                                                                                                           === ownerAtRequest)));
    }
    function project(owner, values) {
      return owner?.store?.ready ? SettingsSnapshot.settings(owner.store, values) : null;
    }
    function readBase(owner) {
      if (!current(owner)) {
        deliver("stale");
        return;
      }
      const settings = project(owner, owner?.settingsScope?.values);
      deliver(settings === null ? "unavailable" : "ok", settings);
    }
    if (placementOrNull === null) {
      root._openSettingsOwner(pluginKey, readBase, directory);
      return;
    }
    const selected = Lists.copy(placementOrNull);
    function mounted() {
      return root.pluginSurfaces(pluginKey).some(row => SettingsSnapshot.sameBarObservation(row, selected));
    }
    if (!api || !mounted() || !current(api.settingsOwner)) {
      Qt.callLater(deliver, "stale");
      return;
    }
    const owner = api.settingsOwner;
    function projectPlacement(values) {
      return current(owner) ? project(owner, values) : null;
    }
    PluginInstances.readBarSettingsSnapshot(api, selected.placement, mounted, projectPlacement, function (status, settings) {
      if (!current(owner) || status === "stale")
        deliver("stale");
      else
        deliver(status, settings);
    });
  }

  property var _updateInterceptor: null
  property var _pluginCaptures: Object.create(null)
  readonly property string _captureNamespace: Quickshell.instanceId + ":" + Date.now() + ":" + Math.random()
  property int _captureSequence: 0

  Timer {
    id: captureRetry
    interval: 2000
    onTriggered: {
      for (const capture of Object.values(root._pluginCaptures))
        capture.retry = false;
      root._drivePluginCaptures();
    }
  }

  function registerUpdateInterceptor(ownerPluginId, handler) {
    const owner = root.getPluginAPI(ownerPluginId) ?? root._pluginLoads[ownerPluginId]?.registration?.api;
    if (!owner || root._retiringPlugins[ownerPluginId] || typeof handler?.claim !== "function" || typeof handler?.updated !== "function")
      return false;
    if (root._updateInterceptor) {
      Logger.w("PluginService", "Replacing update interceptor:", root._updateInterceptor.ownerPluginId, "->", ownerPluginId);
      root.unregisterUpdateInterceptor(root._updateInterceptor.ownerPluginId);
    }
    root._updateInterceptor = {
      ownerPluginId,
      owner,
      handler,
      replayComplete: false
    };
    Qt.callLater(root._drivePluginCaptures);
    return true;
  }

  function unregisterUpdateInterceptor(ownerPluginId) {
    if (root._updateInterceptor?.ownerPluginId !== ownerPluginId)
      return;
    root._updateInterceptor = null;
    for (const capture of Object.values(root._pluginCaptures)) {
      if (capture.ownerPluginId === ownerPluginId && !capture.acknowledged) {
        capture.delivery = null;
        capture.release = true;
      }
    }
    Qt.callLater(root._drivePluginCaptures);
  }

  function _isCurrentUpdateInterceptor(interceptor) {
    return !!interceptor && root._updateInterceptor === interceptor && root.getPluginAPI(interceptor.ownerPluginId) === interceptor.owner;
  }

  function _claimPluginUpdate(pluginId, newVersion) {
    const interceptor = root._updateInterceptor;
    const oldVersion = Registry.getPluginManifest(pluginId)?.version;
    if (!root._isCurrentUpdateInterceptor(interceptor) || !oldVersion || !newVersion || oldVersion === newVersion || !Registry.pluginWorkingCopy(pluginId))
      return null;
    try {
      if (interceptor.handler.claim({
                                      pluginId,
                                      oldVersion,
                                      newVersion
                                    }) === true && root._isCurrentUpdateInterceptor(interceptor))
        return {
          interceptor,
          oldVersion
        };
      Logger.w("PluginService", "Update not claimed:", pluginId);
    } catch (error) {
      Logger.w("PluginService", "Update claim failed:", pluginId, error);
    }
    return null;
  }

  function _reservePluginCapture(pluginId, claim) {
    const capture = {
      pluginId,
      token: root._captureNamespace + ":" + (++root._captureSequence),
      ownerPluginId: claim.interceptor.ownerPluginId,
      publishing: true,
      receipt: null,
      release: !root._isCurrentUpdateInterceptor(claim.interceptor),
      delivery: null,
      acknowledged: false,
      busy: false,
      retry: false
    };
    root._pluginCaptures[capture.token] = capture;
    return capture;
  }

  function _drivePluginCaptures() {
    const interceptor = root._updateInterceptor;
    const captures = Object.values(root._pluginCaptures);
    // Store work does not wait for delivery order or for another event's ack.
    for (const capture of captures) {
      if (capture.publishing || capture.busy || capture.retry)
        continue;
      if (!capture.receipt)
        root._changePluginCapture(capture, "read");
      else if (capture.acknowledged)
        root._changePluginCapture(capture, "capture-ack");
      else if (capture.release) {
        capture.release = false;
        root._changePluginCapture(capture, "capture-release");
      } else if (root._isCurrentUpdateInterceptor(interceptor) && interceptor.ownerPluginId === capture.ownerPluginId && !capture.delivery && !capture.receipt.held && !root._pluginReplacements[capture.pluginId]) {
        root._changePluginCapture(capture, "capture-hold");
      }
    }
    // Non-index tokens retain insertion order. Replacements serialize per
    // target, so reservation order is activation order, even before receipts.
    const blocked = new Set();
    for (const capture of captures) {
      if (!root._isCurrentUpdateInterceptor(interceptor))
        return;
      if (root._pluginCaptures[capture.token] !== capture || capture.ownerPluginId !== interceptor.ownerPluginId || capture.acknowledged || capture.delivery || blocked.has(capture.pluginId))
        continue;
      if (capture.publishing || capture.busy || capture.retry || !capture.receipt?.held || root._pluginReplacements[capture.pluginId])
        blocked.add(capture.pluginId);
      else
        root._deliverPluginCapture(capture, interceptor);
    }
    // Check the live set: an updated callback may have admitted more work.
    if (!root._isCurrentUpdateInterceptor(interceptor) || interceptor.replayComplete || Object.values(root._pluginCaptures).some(capture => capture.ownerPluginId === interceptor.ownerPluginId && !capture.acknowledged && !capture.delivery))
      return;
    interceptor.replayComplete = true;
    try {
      if (typeof interceptor.handler.replayComplete === "function")
        interceptor.handler.replayComplete();
    } catch (error) {
      Logger.w("PluginService", "Update replay completion failed:", interceptor.ownerPluginId, error);
    }
  }

  function _changePluginCapture(capture, action) {
    // A release/reacquire must never race another command for the same event.
    capture.busy = true;
    Registry._runInstallStore([action, capture.pluginId, capture.token], function (result, error) {
      if (root._pluginCaptures[capture.token] !== capture)
        return;
      capture.busy = false;
      if (error) {
        if (action === "capture-release")
          capture.release = true;
        capture.retry = true;
        captureRetry.start();
        return;
      }
      capture.receipt = action === "read" ? result.capture : result;
      if (!capture.receipt)
        delete root._pluginCaptures[capture.token];
      Qt.callLater(root._drivePluginCaptures);
    });
  }

  function _deliverPluginCapture(capture, interceptor) {
    const delivery = {};
    capture.delivery = delivery;
    const receipt = capture.receipt;
    const acknowledge = () => {
      if (root._pluginCaptures[capture.token] !== capture || capture.delivery !== delivery || !root._isCurrentUpdateInterceptor(interceptor))
        return;
      capture.delivery = null;
      capture.acknowledged = true;
      Qt.callLater(root._drivePluginCaptures);
    };
    try {
      interceptor.handler.updated({
                                    pluginId: capture.pluginId,
                                    activationId: receipt.activationId,
                                    oldVersion: receipt.oldVersion,
                                    newVersion: receipt.newVersion,
                                    installedDir: receipt.installedDir,
                                    acknowledge
                                  });
    } catch (error) {
      Logger.w("PluginService", "Update notification failed:", capture.pluginId, error);
    }
  }

  function _forgetPluginCaptures(pluginId) {
    for (const capture of Object.values(root._pluginCaptures)) {
      if (capture.pluginId === pluginId)
        delete root._pluginCaptures[capture.token];
    }
  }

  function _workingCopyOwnerAvailable(ownerPluginId) {
    const ownerOperation = root._pluginReplacements[ownerPluginId];
    return Registry.isPluginEnabled(ownerPluginId) && Registry.isPluginDownloaded(ownerPluginId) && ownerOperation?.kind !== "disable" && ownerOperation?.kind !== "remove";
  }

  function setPluginWorkingCopy(pluginId, dir, ownerPluginId = "", callback = null, options = null) {
    const request = root._workingCopyRequest(pluginId, dir, options);
    if (ownerPluginId && !root._workingCopyOwnerAvailable(ownerPluginId))
      return root._completeWorkingCopy(callback, "plugin-owner-unavailable", request, "refused");
    const directory = Registry.validatePluginWorkingCopy(pluginId, dir);
    return directory ? root._requestPluginWorkingCopy(pluginId, directory, ownerPluginId, callback, false, request) : root._completeWorkingCopy(callback, "plugin-working-copy-invalid", request, "refused");
  }

  function clearPluginWorkingCopy(pluginId, callback = null, options = null) {
    const owner = typeof options?.ownerPluginId === "string" ? options.ownerPluginId : "";
    return root._requestPluginWorkingCopy(pluginId, "", owner, callback, false, root._workingCopyRequest(pluginId, Registry.getInstalledPluginDir(pluginId), options));
  }

  function _workingCopyRequest(pluginId, directory, options = null) {
    const suppliedId = options?.requestId;
    return {
      pluginKey: pluginId,
      requestId: typeof suppliedId === "string" || typeof suppliedId === "number" ? suppliedId : "working-copy:" + (++root._workingCopyRequestSequence),
      requestedRevisionId: Receipts.nativeRevision(directory),
      entries: Receipts.notAttemptedEntries(Registry.getPluginManifest(pluginId))
    };
  }

  function _completeWorkingCopy(callback, error, request, outcome) {
    if (typeof callback === "function") {
      try {
        const loaded = root.loadedPlugins[request.pluginKey];
        callback(Receipts.nativeCompletion(request, loaded?.serving ? Receipts.nativeRevision(loaded.api.pluginDir) : null, outcome, error));
      } catch (exception) {
        Logger.e("PluginService", "Working copy callback failed:", exception);
      }
    }
    return !error;
  }

  function _inactiveWorkingCopyError(pluginId, dir, owner, callback, releaseInactive, previous) {
    // An inactive selection must not pass a live consumer or a pending load.
    if (root._settingsOwners[pluginId] || root._pluginLoads[pluginId] || root.isPluginLoaded(pluginId))
      return "plugin-not-enabled";
    // Keep callback-less legacy calls and service-owned teardown unchanged.
    if (!callback || releaseInactive)
      return null;
    if (!owner)
      return "plugin-not-enabled";
    if (Registry.isRetired(pluginId) || !Registry.isPluginDownloaded(pluginId))
      return "plugin-working-copy-invalid";
    if (!root._workingCopyOwnerAvailable(owner))
      return "plugin-owner-unavailable";
    // A set arrives only after validation; a clear must name the dormant owner.
    return !dir && previous?.owner !== owner ? "plugin-working-copy-owner-mismatch" : null;
  }

  // True means accepted; the receipt distinguishes selection from serving.
  function _requestPluginWorkingCopy(pluginId, dir, owner, callback, releaseInactive = false, request = null) {
    request = request || root._workingCopyRequest(pluginId, dir || Registry.getInstalledPluginDir(pluginId));
    if (root._pluginReplacements[pluginId] || root._retiringPlugins[pluginId])
      return root._completeWorkingCopy(callback, "plugin-replacement-in-progress", request, "refused");
    const previous = Registry.workingCopySelection(pluginId);
    if (!Registry.isPluginEnabled(pluginId)) {
      const error = root._inactiveWorkingCopyError(pluginId, dir, owner, callback, releaseInactive, previous);
      if (error)
        return root._completeWorkingCopy(callback, error, request, "refused");
      Registry.selectPluginWorkingCopy(pluginId, dir, owner);
      return root._completeWorkingCopy(callback, null, request, "selected-not-loaded");
    }
    const api = root.getPluginAPI(pluginId);
    if ((previous?.dir || "") === dir && api?.pluginDir === Registry.getPluginDir(pluginId) && !root._pluginLoads[pluginId] && !root.hasPluginError(pluginId)) {
      Registry.selectPluginWorkingCopy(pluginId, dir, owner);
      return root._completeWorkingCopy(callback, null, request, "unchanged");
    }
    // A directory selection is a reload, not a request to stage a local catalog.
    return root._requestPluginReplacement(pluginId, "reload", null, callback, {
                                            previous,
                                            request,
                                            previousRuntime: api ? {
                                                                     manifest: api.manifest,
                                                                     dir: api.pluginDir
                                                                   } : null,
                                            dir,
                                            owner: dir ? owner : ""
                                          });
  }

  function _ownedWorkingCopyTargets(owner) {
    const targets = new Set(Registry.ownedWorkingCopyTargets(owner));
    // A transition can publish before it completes, or restore its old
    // selection on failure. Reserve both owners until it settles.
    for (const key of Object.keys(root._pluginReplacements)) {
      const change = root._pluginReplacements[key].workingCopy;
      if (change && (change.owner === owner || change.previous?.owner === owner))
        targets.add(key);
    }
    return Array.from(targets);
  }

  function hasOwnedPluginWorkingCopies(owner) {
    return root._pluginReplacements[owner]?.kind === "disable" || root._ownedWorkingCopyTargets(owner).length > 0;
  }

  function _releaseOwnedWorkingCopies(owner, operation, done) {
    const targets = root._ownedWorkingCopyTargets(owner);
    const busy = targets.find(key => root._pluginReplacements[key] || root._retiringPlugins[key] || root._pluginLoads[key]);
    const fail = (key, error) => {
      operation.teardownFailed = true;
      root._replacementFailed(owner, operation, {
                                ok: false,
                                code: "runtime",
                                phase: "teardown",
                                detail: key + ": " + error
                              });
    };
    if (busy) {
      fail(busy, "plugin-replacement-in-progress");
      return;
    }
    function releaseNext() {
      const key = targets.shift();
      if (key === undefined) {
        // An independent clear can temporarily publish a different selection.
        // Do not proceed if it could still restore an owned copy.
        const remaining = root._ownedWorkingCopyTargets(owner);
        if (remaining.length)
          fail(remaining[0], "plugin-replacement-in-progress");
        else
          done();
        return;
      }
      if (Registry.workingCopySelection(key)?.owner !== owner) {
        // It may have been released independently while another target closed.
        Qt.callLater(releaseNext);
        return;
      }
      root._requestPluginWorkingCopy(key, "", "", result => {
        if (result.ok)
          Qt.callLater(releaseNext);
        else
          fail(key, result.error);
      }, true);
    }
    releaseNext();
  }

  // Entry points outlive registry removal and destroy() returns. Keep their
  // preference APIs until the actual QObject destruction stacks have unwound.
  function retainPluginEntry(item) {
    if (!item || !("pluginApi" in item) || !item.pluginApi)
      return;
    root.retainPluginConsumer(item, item.pluginApi);
  }
  function retainPluginConsumer(item, api) {
    while (api && "base" in api)
      api = api.base;
    if (!api || !("settingsOwner" in api) || !api.settingsOwner || api.settingsOwner.closed)
      return;
    var key = api.pluginId;
    var entries = _pluginEntries[key] || [];
    if (entries.some(function (entry) {
      return entry.item === item;
    }))
      return;
    var entry = {
      item: item,
      api: api
    };
    entries.push(entry);
    _pluginEntries[key] = entries;
    item.Component.destruction.connect(function () {
      // Component.destruction precedes child destruction and other attached
      // handlers. The queued release observes the end of that whole stack.
      Qt.callLater(function () {
        var current = root._pluginEntries[key] || [];
        root._pluginEntries[key] = current.filter(function (candidate) {
          return candidate !== entry;
        });
        root._settlePluginUnload(key);
      });
    });
  }

  // One requested-save lifetime for shared and placement APIs. Waiting here
  // never flushes manual edits that the plugin did not ask to publish.
  function savePluginSettings(api, handle, callback) {
    var base = api;
    while (base && "base" in base)
      base = base.base;
    var replaced = "base" in api && (api._placementReplaced || (api._retired && api.placement) || api.settingsError === "overlay-identity");
    if (replaced || !handle || !api.settingsReady || !base || !base.settingsOwner || base.settingsOwner.closed || base.settingsOwner.status !== "Ready") {
      var code = replaced ? "overlay-identity" : "plugin-owner";
      Qt.callLater(function () {
        if (typeof callback === "function")
          callback({
                     status: "failed",
                     error: {
                       code: code
                     }
                   });
      });
      return false;
    }
    var selected = "base" in api ? PluginInstances.address(api.placement) : null;
    if ("base" in api && !selected) {
      Qt.callLater(function () {
        if (typeof callback === "function")
          callback({
                     status: "failed",
                     error: {
                       code: "overlay-identity"
                     }
                   });
      });
      return false;
    }
    var store = selected ? Settings.store : base.settingsOwner.store;
    var paths = selected ? [selected.path] : [["settings"]];
    return root._savePluginSelection(api, store, paths, callback);
  }
  function _savePluginSelection(api, store, paths, callback) {
    if (!root._pluginSaveStores.some(function (entry) {
      return entry === store;
    })) {
      root._pluginSaveStores = root._pluginSaveStores.filter(function (entry) {
        return entry !== null;
      }).concat([store]);
      store.completed.connect(function (result) {
        root._observePluginSaveCoverage(store, result);
      });
    }
    var sequence = ++root._pluginSaveSequence;
    api._pendingSettingsSaves++;
    return store.saveSelected(paths, function (result) {
      var coveredFailure = false;
      var confirmed = result.coveredRevisions || {};
      var coverage = result.coverage || [];
      // Confirmed coverage from a newer requested save supersedes an older
      // failure on those keys, even when that later receipt is partial.
      var successes = coverage.filter(function (entry) {
        return Object.prototype.hasOwnProperty.call(confirmed, entry.sourceId);
      });
      root._pluginSaveFailures = root._pluginSaveFailures.filter(function (failure) {
        if (failure.store !== store || failure.sequence > sequence)
          return true;
        if (!failure.paths.length) {
          var keep = result.status === "failed" || JSON.stringify(failure.selection) !== JSON.stringify(paths);
          coveredFailure = coveredFailure || !keep;
          return keep;
        }
        var remaining = failure.paths.length;
        failure.paths = failure.paths.filter(function (path) {
          if (successes.some(function (entry) {
            return JSON.stringify(entry.path) === JSON.stringify(path);
          }))
            return false;
          // A successful bounded request also proves there is no earlier
          // eligible work left in its selection (nothing_to_save included).
          return result.status === "failed" || !paths.some(function (selected) {
            return selected.length <= path.length && selected.every(function (part, index) {
              return part === path[index];
            });
          });
        });
        coveredFailure = coveredFailure || remaining !== failure.paths.length;
        return failure.paths.length > 0;
      });
      if (result.status === "failed") {
        var failedPaths = coverage.filter(function (entry) {
          return !Object.prototype.hasOwnProperty.call(confirmed, entry.sourceId);
        }).map(function (entry) {
          return entry.path.slice();
        });
        root._pluginSaveFailures.push({
                                        api: api,
                                        store: store,
                                        sequence: sequence,
                                        paths: failedPaths,
                                        selection: paths,
                                        result: result
                                      });
      }
      if (coveredFailure)
        Qt.callLater(root.pluginSaveCoverageChanged);
      api._lastSettingsSave = result;
      try {
        root.pluginSettingsCompleted(api.pluginId, result);
        if (typeof callback === "function")
          callback(result);
      } finally {
        api._pendingSettingsSaves--;
        root._completePluginSaves(api);
      }
    });
  }
  function _observePluginSaveCoverage(store, result) {
    var confirmed = result.coveredRevisions || {};
    var covered = (result.coverage || []).filter(function (entry) {
      return Object.prototype.hasOwnProperty.call(confirmed, entry.sourceId);
    });
    if (!covered.length)
      return;
    // All successful writers on the native owner supersede older failed
    // coverage, not only another call through this API (dialogs/autosave too).
    var coveredFailure = false;
    root._pluginSaveFailures = root._pluginSaveFailures.filter(function (failure) {
      if (failure.store !== store || !failure.paths.length)
        return true;
      var remaining = failure.paths.length;
      failure.paths = failure.paths.filter(function (path) {
        return !covered.some(function (entry) {
          return JSON.stringify(entry.path) === JSON.stringify(path);
        });
      });
      coveredFailure = coveredFailure || remaining !== failure.paths.length;
      return failure.paths.length > 0;
    });
    if (coveredFailure)
      Qt.callLater(root.pluginSaveCoverageChanged);
  }
  function _completePluginSaves(api) {
    if (api._pendingSettingsSaves)
      return;
    var waiters = api._settingsSaveWaiters;
    api._settingsSaveWaiters = [];
    var failure = root._pluginSaveFailures.find(function (entry) {
      return entry.api === api;
    });
    var result = failure ? failure.result : (api._lastSettingsSave && api._lastSettingsSave.status !== "failed" ? api._lastSettingsSave : {
                                                                                                                    status: "nothing_to_save"
                                                                                                                  });
    waiters.forEach(function (callback) {
      callback(result);
    });
  }
  function waitForPluginSaves(api, callback, retry) {
    if (retry && !api._pendingSettingsSaves) {
      var failures = root._pluginSaveFailures.filter(function (entry) {
        return entry.api === api;
      });
      var first = failures[0];
      if (first && first.paths.length) {
        var paths = [];
        failures.forEach(function (failure) {
          failure.paths.forEach(function (path) {
            if (!paths.some(function (selected) {
              return JSON.stringify(selected) === JSON.stringify(path);
            }))
              paths.push(path.slice());
          });
        });
        root._savePluginSelection(api, first.store, paths, function () {
          root.waitForPluginSaves(api, callback, false);
        });
        return;
      }
    }
    api._settingsSaveWaiters.push(callback);
    Qt.callLater(function () {
      root._completePluginSaves(api);
    });
  }
  function retainPluginEditor(editor, api) {
    root.retainPluginConsumer(editor, api);
    var base = api;
    while (base && "base" in base)
      base = base.base;
    var key = base.pluginId;
    editor.ownerCurrent = function () {
      return base !== null && root.getPluginAPI(key) === base;
    };
    // Factory-created editors close on discard; declarative test consumers
    // keep their ordinary parent-owned lifetime.
    editor.closedChanged.connect(function () {
      if (editor.closed)
        editor.destroy();
    });
  }

  function _settlePluginUnload(pluginId) {
    var retirement = _retiringPlugins[pluginId];
    if (!retirement || !retirement.notified || retirement.settling || (_pluginEntries[pluginId] || []).length)
      return;
    retirement.settling = true;
    var retry = retirement.retry === true;
    retirement.retry = false;
    function finish(result) {
      retirement.settling = false;
      retirement.failed = result.status === "failed";
      if (result.status !== "failed") {
        if (retirement.owner) {
          if (root._settingsOwners[pluginId] === retirement.owner)
            delete root._settingsOwners[pluginId];
          retirement.owner.detach();
          retirement.owner.destroy();
        }
        delete root._retiringPlugins[pluginId];
        delete root._pluginEntries[pluginId];
        root._transitionLifecycle(pluginId, {
                                    type: "release",
                                    generation: retirement.generation
                                  });
      } else {
        // Keep failed requested work and its APIs available for explicit Retry.
        root.recordPluginError(pluginId, "settings", "Final plugin settings save failed; preferences retained");
      }
      var callbacks = retirement.callbacks;
      retirement.callbacks = [];
      callbacks.forEach(function (callback) {
        callback(result);
      });
    }
    PluginInstances.settlePlugin(pluginId, function (result) {
      if (result.status === "failed") {
        finish(result);
        return;
      }
      if (retirement.api)
        root.waitForPluginSaves(retirement.api, finish, retry);
      else
        finish({
                 status: "nothing_to_save"
               });
    }, retry);
  }

  Component {
    id: preferenceOwnerFactory
    PluginPreferenceOwner {}
  }
  Component {
    id: preferenceEditorFactory
    PluginPreferenceEditor {}
  }

  // External profile IO must settle the actual owners, not serialize their
  // GUI values. Captured owner identities also fence plugin load/unload.
  function synchronizePreferences(operation, callback) {
    function readyOwners() {
      return Object.keys(root._settingsOwners).sort().filter(function (key) {
        var owner = root._settingsOwners[key];
        return owner && !owner.closed && owner.status === "Ready";
      }).map(function (key) {
        return {
          key: key,
          owner: root._settingsOwners[key]
        };
      });
    }
    var owners = readyOwners();
    function unchanged() {
      var currentOwners = readyOwners();
      return currentOwners.length === owners.length && owners.every(function (entry, index) {
        return currentOwners[index].key === entry.key && currentOwners[index].owner === entry.owner;
      });
    }
    function failed(code) {
      callback({
                 status: "failed",
                 refreshState: "not_refreshed",
                 error: {
                   code: code
                 }
               });
    }
    var fences = [];
    function current() {
      return unchanged() && fences.every(function (fence) {
        return fence.paths.every(function (path, index) {
          return fence.store.info(path).latestInput === fence.inputs[index];
        });
      });
    }
    function greater(a, b) {
      return a.length > b.length || (a.length === b.length && a > b);
    }
    function next(index) {
      if (!unchanged()) {
        failed("profile-owner-changed");
        return;
      }
      if (index > owners.length) {
        if (!current()) {
          failed("profile-concurrent-edit");
          return;
        }
        callback({
                   status: "current",
                   refreshState: "current",
                   isCurrent: current
                 });
        return;
      }
      var store = index === 0 ? Settings.store : owners[index - 1].owner.store;
      var paths = index === 0 ? store.inputPaths : store.settingsKeys.map(function (key) {
        return ["settings", key];
      });
      store[operation](function (result) {
        // Plain store save/reload receipts do not carry editor refreshState.
        // Their settled owner and unresolved-group facts fence this workflow.
        if (["saved", "nothing_to_save", "reloaded"].indexOf(result.status) === -1 || (result.unresolvedGroups && result.unresolvedGroups.length)) {
          var ownerKey = index === 0 ? "shell" : owners[index - 1].key;
          var blockers = (result.unresolvedGroups || []).map(function (token) {
            var info = store.groupInfo(token);
            return {
              ownerKey: ownerKey,
              groupToken: token,
              requestKey: info.requestKey || "",
              state: info.state || "unresolved"
            };
          });
          callback(Object.assign({}, result, {
                                   preferenceOwnerKey: ownerKey,
                                   preferenceBlockers: blockers
                                 }));
          return;
        }
        var inputs = paths.map(function (path) {
          return store.info(path).latestInput;
        });
        if (inputs.some(function (input) {
          return greater(input, result.inputPrefix);
        })) {
          failed("profile-concurrent-edit");
          return;
        }
        fences.push({
                      store: store,
                      paths: paths,
                      inputs: inputs
                    });
        next(index + 1);
      });
    }
    Qt.callLater(function () {
      if (["save", "reload"].indexOf(operation) === -1) {
        failed("profile-operation");
        return;
      }
      next(0);
    });
  }

  function _openSettingsOwner(pluginId, callback, pluginDir = Registry.getPluginDir(pluginId)) {
  if (_retiringPlugins[pluginId]) {
    _retiringPlugins[pluginId].callbacks.push(function (result) {
      if (result.status === "failed")
      callback(null);
      else
      root._openSettingsOwner(pluginId, callback, pluginDir);
    });
      root._settlePluginUnload(pluginId);
      return;
    }
      var owner = _settingsOwners[pluginId];
      if (!owner) {
        owner = preferenceOwnerFactory.createObject(root, {
          pluginId: pluginId,
          pluginDirectory: pluginDir,
          legacyFile: Registry.getLegacyPluginSettingsFile(pluginId),
          userFile: Registry.getPluginSettingsFile(pluginId),
          configFile: Settings.configDir + "settings/plugins/" + pluginId + ".config.json",
          cacheDirectory: Settings.cacheDir + "plugin-schemas",
          evidenceDirectory: Settings.cacheDir + "plugin-settings-conflicts"
        });
        _settingsOwners[pluginId] = owner;
        owner.completed.connect(function (result) {
          if (["save", "apply", "flush", "close"].indexOf(result.operation) !== -1)
          root.pluginSettingsCompleted(pluginId, result);
        });
        }
          var delivered = false;
          function settled() {
            if (delivered || owner.status === "Loading")
            return;
            delivered = true;
            owner.settled.disconnect(settled);
            var ready = !owner.closed && owner.status === "Ready";
            if (!ready && root._settingsOwners[pluginId] === owner) {
              delete root._settingsOwners[pluginId];
              if (!owner.closed)
              owner.detach();
              owner.destroy();
            }
              callback(ready ? owner : null);
            }
            owner.settled.connect(settled);
            Qt.callLater(settled);
          }

            // Keep the callback-shaped reader on the same native owner as runtime APIs.
            // This returns its namespace, never a second mutable preferences snapshot.
            function loadPluginSettings(pluginId, callback) {
              root._openSettingsOwner(pluginId, function (owner) {
                if (typeof callback === "function")
                callback(owner ? owner.settingsScope.values : null);
              });
            }

            // Loaded plugin instances

            // Available plugins from all sources (fetched from registries)
            property var _catalogRows: []
            property int _catalogStateRevision: 0
            readonly property var availablePlugins: {
              void (_catalogStateRevision);
              return PluginRetirement.availablePlugins(_catalogRows, Registry.isRetired, Registry.isPluginDownloaded, Registry.isPluginEnabled);
            }
            onAvailablePluginsChanged: availablePluginsUpdated()

            // Plugin updates available: { pluginId: { currentVersion, availableVersion } }
            property var pluginUpdates: ({})

            // Plugin updates that require a newer Noctalia version: { pluginId: { currentVersion, availableVersion, minNoctaliaVersion } }
            property var pluginUpdatesPending: ({})

            // Plugin load errors: { pluginId: { error: string, entryPoint: string, timestamp: date } }
            property var pluginErrors: ({})
            property var _pluginOperationErrors: ({})
            signal pluginLoadError(string pluginId, string entryPoint, string error)

            // Track currently installing plugins: { pluginId: true }
            property var installingPlugins: ({})

            // Hot reload: file watchers for plugin directories
            property var pluginFileWatchers: ({}) // { pluginId: FileView }
            property list<string> pluginHotReloadEnabled: [] // List of pluginIds that have hot reload enabled

            // Track active fetches
            property var activeFetches: ({})

            property bool initialized: false
            property bool pluginsFullyLoaded: false

            // Plugin container from shell.qml (for placing Main instances in graphics scene)
            property var pluginContainer: null

            // Screen detector from shell.qml (for withCurrentScreen in plugin API)
            property var screenDetector: null
            property var shellRequestScreenDetector: null
            property var _pendingShellRequest: null

            function openPluginSettingsOnCurrentScreen(owner, current): bool {
              function present(output) {
                const popup = PanelService.getPluginPopupMenuWindow(output);
                return !!popup && current() && BarService.openPluginSettingsIn(popup, output, owner.manifest, current);
              }
              return dispatchMainShellRequest(owner, present, null);
            }

            function dispatchMainShellRequest(owner, dispatch, refused, closesOn = null): bool {
              if (!owner._feedbackCurrent())
                return false;
              const detector = shellRequestScreenDetector;
              const pending = {
                owner,
                dispatch,
                refused,
                closesOn
              };
              const previous = _pendingShellRequest;
              _pendingShellRequest = pending;
              if (previous) {
                if (previous.refused)
                  Qt.callLater(previous.refused);
                return true;
              }
              if (!detector)
                return admitMainShellRequest(PanelService.findScreenForPanels());
              let synchronous = true;
              let accepted = true;
              function detected(output) {
                const request = root._pendingShellRequest;
                accepted = root.admitMainShellRequest(output);
                if (!synchronous && !accepted && request?.refused)
                  request.refused();
              }
              detector.withCurrentScreen(detected, true, () => detected(null));
              synchronous = false;
              return accepted;
            }

            function admitMainShellRequest(screen): bool {
              const request = _pendingShellRequest;
              _pendingShellRequest = null;
              if (!request?.owner?._feedbackCurrent())
                return false;
              const eligible = PanelService.shellRequestOutputEligible(screen);
              // What is open there can still close on a screen where it may no longer open.
              if (!eligible && request.closesOn?.(screen) && request.dispatch(screen))
                return true;
              const output = eligible ? screen : PanelService.findScreenForPanels();
              return !!output && request.dispatch(output);
            }

            // Track if we need to initialize once container is ready
            property bool needsInit: false

            // Watch for pluginContainer to be set
            onPluginContainerChanged: {
              if (root.pluginContainer && root.needsInit) {
                Logger.d("PluginService", "Plugin container now available, initializing plugins");
                root.needsInit = false;
                root.init();
              }
            }

            function openWallpaperSettings() {
              SettingsPanelService.openToTab(SettingsPanel.Tab.Wallpaper, -1, Quickshell.screens[0]);
            }

            function openAvailablePlugins() {
              SettingsPanelService.openToTab(SettingsPanel.Tab.Plugins, 1, Quickshell.screens[0]);
            }

            function showRetirementNotice(notices) {
              // A single toast covers every retired plugin even when new toasts replace older ones.
              const description = PluginRetirement.noticeMessage(notices, I18n.tr);
              if (PluginRetirement.noticeDestination(notices) === "available-plugins")
                ToastService.showNotice(I18n.tr("toast.plugins-retired"), description, "", 12000, I18n.tr("panels.plugins.open-plugins-tab"), root.openAvailablePlugins);
              else
                ToastService.showNotice(I18n.tr("toast.wallpaper-retired"), description, "", 12000, I18n.tr("toast.open-wallpaper-settings"), root.openWallpaperSettings);
            }

            // Listen for PluginRegistry to finish loading
            Connections {
              target: Registry

              function onPluginsRetired(notices) {
                root.showRetirementNotice(notices);
              }

              function onPluginsChanged() {
                root._catalogStateRevision++;
                if (!root.initialized) {
                  if (root.pluginContainer) {
                    // Container already available, init now
                    root.init();
                  } else {
                    // Container not ready, wait for it
                    Logger.d("PluginService", "Deferring plugin init until container is ready");
                    root.needsInit = true;
                  }
                }
              }
            }

            // When debug mode is disabled, tear down all hot reload watchers
            Connections {
              target: Settings

              function onIsDebugChanged() {
                if (!Settings.isDebug && root.pluginHotReloadEnabled.length > 0) {
                  Logger.i("PluginService", "Debug mode disabled, removing all hot reload watchers");
                  // Remove watchers for all hot-reload-enabled plugins
                  var plugins = root.pluginHotReloadEnabled.slice(); // copy since we mutate
                  for (var i = 0; i < plugins.length; i++) {
                    removePluginFileWatcher(plugins[i]);
                  }
                  root.pluginHotReloadEnabled = [];
                }
              }
            }

            // Listen for language changes to reload plugin translations
            Connections {
              target: I18n

              function onLangCodeChanged() {
                Logger.d("PluginService", "Language changed to:", I18n.langCode, "- reloading plugin translations");

                for (const pluginId of Object.keys(root.loadedPlugins))
                  root._refreshPluginTranslations(pluginId, false);

                // Update translation file watchers to watch the new language's files
                if (root.pluginHotReloadEnabled.length > 0) {
                  updateTranslationWatchers();
                }
              }
            }

            // Track pending plugin loads for init completion
            property int _pendingPluginLoads: 0

            function init() {
              if (root.initialized) {
                Logger.d("PluginService", "Already initialized, skipping");
                return;
              }

              Logger.i("PluginService", "Initializing plugin system");
              root.initialized = true;

              // Debug: Check what's in PluginRegistry
              var allInstalled = Registry.getAllInstalledPluginIds();
              Logger.d("PluginService", "All installed plugins:", JSON.stringify(allInstalled));
              Logger.d("PluginService", "Plugin states:", JSON.stringify(Registry.pluginStates));

              // Load all enabled plugins
              var enabledIds = Registry.getEnabledPluginIds();
              Logger.i("PluginService", "Found", enabledIds.length, "enabled plugins:", JSON.stringify(enabledIds));

              // Count plugins that need to be loaded
              var pluginsToLoad = [];
              for (var i = 0; i < enabledIds.length; i++) {
                var manifest = Registry.getPluginManifest(enabledIds[i]);
                if (manifest) {
                  pluginsToLoad.push(enabledIds[i]);
                } else {
                  Logger.w("PluginService", "Plugin", enabledIds[i], "is enabled but not found on disk - install");
                  var sourceUrl = Registry.getPluginSourceUrl(enabledIds[i]);
                  root.installPlugin({
                                       id: enabledIds[i],
                                       source: {
                                         url: sourceUrl
                                       }
                                     }, false, function (success, error, registeredKey) {
                                       if (success) {
                                         ToastService.showNotice(I18n.tr("panels.plugins.title"), I18n.tr("panels.plugins.install-success", {
                                                                                                            "plugin": registeredKey
                                                                                                          }));
                                         // Load the plugin since it was already enabled (state persisted but files were missing)
                                         loadPlugin(registeredKey, function () {
                                           root.addWidgetToBar("plugin:" + registeredKey, "right");
                                         });
                                       }
                                     });
                }
              }

              // If no plugins to load, mark as complete immediately
              if (pluginsToLoad.length === 0) {
                root.pluginsFullyLoaded = true;
                Logger.i("PluginService", "No plugins to load");
                root.allPluginsLoaded();
                root._isStartupCheck = true;
                refreshAvailablePlugins();
                return;
              }

              // Track pending loads
              root._pendingPluginLoads = pluginsToLoad.length;

              // Load all plugins (async - they will call _onPluginLoadComplete when done)
              for (var j = 0; j < pluginsToLoad.length; j++) {
                Logger.d("PluginService", "Attempting to load plugin:", pluginsToLoad[j]);
                loadPlugin(pluginsToLoad[j], null, null, true);
              }
            }

            // Called when a plugin finishes loading (success or failure)
            function _onPluginLoadComplete() {
              if (root._pendingPluginLoads <= 0)
                return;
              root._pendingPluginLoads--;

              if (root._pendingPluginLoads <= 0) {
                // All plugins finished loading
                root.pluginsFullyLoaded = true;
                Logger.i("PluginService", "All plugins loaded");
                root.allPluginsLoaded();

                // Fetch available plugins from all sources
                root._isStartupCheck = true;
                refreshAvailablePlugins();
              }
            }

            // One batch, with one terminal receipt per source (success or failure).
            property var _catalogBatch: null
            property int _catalogSourceRevision: 0
            property bool _catalogManualQueued: false
            property var updateCheckResult: null

            Connections {
              target: Registry

              function onPluginSourcesChanged() {
                root._catalogSourceRevision++;
                if (!root.pluginsFullyLoaded)
                  return;
                const sources = new Map(Registry.getEnabledSources().map(source => [source.url, source]));
                root._catalogRows = root._catalogRows.filter(row => sources.has(row.source.url)).map(row => Object.assign({}, row, {
                                                                                                                            source: sources.get(row.source.url)
                                                                                                                          }));
                Qt.callLater(root.refreshAvailablePlugins);
              }
            }

            function refreshAvailablePlugins(manual) {
              if (root._catalogBatch) {
                if (manual === true) {
                  if (root._catalogBatch.revision === root._catalogSourceRevision)
                    root._catalogBatch.manual = true;
                  else
                    root._catalogManualQueued = true;
                }
                return;
              }
              const sources = Registry.getEnabledSources();
              const batch = {
                revision: root._catalogSourceRevision,
                pending: sources.length,
                manual: manual === true,
                plugins: [],
                errors: []
              };
              root._catalogBatch = batch;
              var active = {};
              sources.forEach((source, slot) => active[slot] = true);
              root.activeFetches = active;
              if (!sources.length) {
                root._finishCatalogBatch(batch);
                return;
              }
              sources.forEach((source, slot) => root._fetchPluginCatalog(batch, source, slot));
            }

            function _fetchPluginCatalog(batch, source, slot) {
              const url = source?.url;
              function settle(error) {
                if (error) {
                  const name = source?.name || (url && Registry.sourceReportId(url)) || "Unknown source";
                  batch.errors.push(name);
                }
                const active = Object.assign({}, root.activeFetches);
                delete active[slot];
                root.activeFetches = active;
                if (--batch.pending === 0)
                  root._finishCatalogBatch(batch);
              }
              Registry.fetchSourceCatalog(typeof url === "string" ? url : "", function (catalog, error, snapshot) {
                if (!error) {
                  catalog.plugins.forEach(function (plugin) {
                    const key = Registry.generateCompositeKey(plugin.id, url);
                    batch.plugins.push(Object.assign({}, plugin, {
                                                       source: source,
                                                       snapshot: snapshot,
                                                       key: key
                                                     }));
                  });
                }
                settle(error);
              });
            }

            function _finishCatalogBatch(batch) {
              root._catalogBatch = null;
              if (batch.revision !== root._catalogSourceRevision) {
                const manual = batch.manual || root._catalogManualQueued;
                root._catalogManualQueued = false;
                root.refreshAvailablePlugins(manual);
                return;
              }
              root._catalogRows = batch.plugins;
              root.performUpdateCheck();
              if (batch.manual)
                root.updateCheckResult = {
                  count: Object.keys(root.pluginUpdates).length,
                  errors: batch.errors
                };
            }

            // Check for plugin ID collision before installation
            function checkPluginCollision(pluginMetadata) {
              var sourceUrl = pluginMetadata.source.url;
              var compositeKey = Registry.generateCompositeKey(pluginMetadata.id, sourceUrl);

              // Check if this exact composite key already exists
              if (Registry.isPluginDownloaded(compositeKey)) {
                return {
                  collision: true,
                  reason: "already_installed",
                  existingKey: compositeKey,
                  message: I18n.tr("panels.plugins.collision-already-installed")
                };
              }

              return {
                collision: false
              };
            }

            // Update discovery and incoming payload admission share this gate. Startup
            // does not re-admit selected versions; unknown shell versions skip only the
            // Atmosphera floor. A declared Noctalia floor checks its major separately.
            function checkPluginCompatibility(metadata) {
              var minAtmo = metadata.minAtmospheraVersion;
              if (minAtmo) {
                if (!Version.versionKnown) {
                  Logger.w("PluginService", "Shell version unknown — skipping minAtmospheraVersion gate for", metadata.id || metadata.name);
                } else if (Version.compareVersions(minAtmo, Version.currentVersion) > 0) {
                  return {
                    compatible: false,
                    track: "atmosphera",
                    requiredVersion: minAtmo
                  };
                }
              }

              var minNoct = metadata.minNoctaliaVersion;
              if (minNoct) {
                var parts = Version.parseVersionParts(minNoct);
                if (parts.length === 0) {
                  Logger.w("PluginService", "Unparseable minNoctaliaVersion", minNoct, "— treating as compatible");
                } else if (parts[0] > Version.noctaliaCompatMajor) {
                  return {
                    compatible: false,
                    track: "noctalia",
                    requiredVersion: minNoct
                  };
                }
              }

              return {
                compatible: true,
                track: "",
                requiredVersion: ""
              };
            }

            function installPlugin(pluginMetadata, skipCollisionCheck, callback) {
              var pluginId = Registry.parseCompositeKey(pluginMetadata.id).pluginId;
              var source = pluginMetadata.source;
              var key = Registry.generateCompositeKey(pluginId, source.url);
              function finished(result) {
                if (callback)
                  callback(result.status === "completed", result.status === "completed" ? null : result.presentation, key, result);
              }
              function refused(success, presentation, result) {
                finished(result);
              }
              if (Registry.isRetired(pluginId)) {
                return root._refusePluginOperation(pluginId, "install", "retired", refused);
              }
              var collision = skipCollisionCheck ? null : checkPluginCollision(pluginMetadata);
              if (collision?.collision) {
                return root._refusePluginOperation(key, "install", "already-installed", refused);
              }
              return root._requestPluginReplacement(key, "install", source.url, finished, null, pluginMetadata.snapshot);
            }

            function uninstallPlugin(pluginId, callback) {
              return root._requestPluginReplacement(pluginId, "remove", null, function (result) {
                if (callback)
                  callback(result.status === "completed", result.status === "completed" ? null : result.presentation, result);
              });
            }

            // Enable a plugin (compositeKey is the full key like "abc123:my-plugin" or plain "my-plugin")
            function enablePlugin(compositeKey, skipAddToBar) {
              if (Registry.isRetired(compositeKey) || Registry.unsupportedPlugins[compositeKey])
                return false;
              if (Registry.isPluginEnabled(compositeKey)) {
                Logger.w("PluginService", "Plugin already enabled:", compositeKey);
                return true;
              }

              if (!Registry.isPluginDownloaded(compositeKey)) {
                Logger.e("PluginService", "Cannot enable: plugin not downloaded:", compositeKey);
                return false;
              }

              Registry.setPluginEnabled(compositeKey, true);
              loadPlugin(compositeKey, skipAddToBar ? null : function (manifest) {
                // Registration makes retained rows visible before the duplicate check.
                if (root.addWidgetToBar("plugin:" + compositeKey, "right")) {
                  ToastService.showNotice(I18n.tr("toast.plugin-widget-added"), I18n.tr("toast.plugin-widget-added-desc", {
                                                                                          "name": manifest.name || compositeKey,
                                                                                          "section": "right"
                                                                                        }), "puzzle");
                }
              });

              root.pluginEnabled(compositeKey);

              return true;
            }

            // Selection is captured before any delayed submit; all local targets share
            // one batch, so a missing/stale target cannot leave partial placement changes.
            // It may wait for an earlier edit; stillMeant is asked again at its turn.
            function _capturePlacementBatch(targets, onChanged, stillMeant) {
              if (!targets.length)
                return null;
              var first = targets[0];
              var commands = Settings.createRecordListEditor(first.path, first.listAddress, targets.slice(1).map(function (target) {
                return {
                  path: target.path,
                  listAddress: target.listAddress,
                  ensure: target.ensure === true
                };
              }), {
                                                               ensure: first.ensure === true
                                                             });
              if (!commands)
                return null;
              var edits = [];
              targets.forEach(function (target, selection) {
                target.edits.forEach(function (edit) {
                  edits.push(Object.assign({}, edit, {
                                             at: commands.target(selection)
                                           }));
                });
              });
              return {
                submit: function (callback) {
                  return commands.submit(edits, function (result) {
                    commands.detach();
                    if (result.status === "admitted" && result.refreshState === "current" && typeof onChanged === "function")
                      onChanged();
                    if (typeof callback === "function")
                      callback(result);
                  }, stillMeant);
                },
                detach: function () {
                  commands.detach();
                }
              };
            }

            function _firstPlacementMonitors(monitors) {
              var names = [];
              return monitors.slice().filter(function (monitor) {
                if (names.indexOf(monitor.name) !== -1)
                  return false;
                names.push(monitor.name);
                return true;
              });
            }

            function _screenWidgetTarget(name, section) {
              return {
                path: ["bar", "screenOverrides"],
                listAddress: [
                  {
                    field: "name",
                    equals: name
                  },
                  {
                    key: "widgets"
                  },
                  {
                    key: section
                  }
                ]
              };
            }

            // Where a new widget goes: the shared bar, and every monitor with its own
            // widgets. Null when the shared bar has it already.
            function _barInsertionTargets(widgetId, section) {
              var sections = ["left", "center", "right"];
              if (sections.indexOf(section) === -1)
                return null;
              if (sections.some(function (key) {
                return Settings.data.bar.widgets[key].slice().some(function (row) {
                  return row.id === widgetId;
                });
              }))
                return null;
              var targets = [
                    {
                      path: ["bar", "widgets", section],
                      listAddress: [],
                      edits: [
                        {
                          op: "insert",
                          index: Settings.data.bar.widgets[section].length,
                          value: {
                            id: widgetId
                          }
                        }
                      ]
                    }
                  ];
              root._firstPlacementMonitors(Settings.data.bar.screenOverrides).forEach(function (monitor) {
                if (!monitor.widgets || sections.some(function (key) {
                  return (monitor.widgets[key] || []).some(function (row) {
                    return row.id === widgetId;
                  });
                }))
                  return;
                var target = root._screenWidgetTarget(monitor.name, section);
                target.ensure = true;
                target.edits = [
                      {
                        op: "insert",
                        index: (monitor.widgets[section] || []).length,
                        value: {
                          id: widgetId
                        }
                      }
                    ];
                targets.push(target);
              });
              return targets;
            }

            function _samePlacementLists(first, second) {
              const lists = targets => JSON.stringify(targets.map(target => [target.path, target.listAddress]));
              return first !== null && second !== null && lists(first) === lists(second);
            }

            function createBarWidgetInsertion(widgetId, section) {
              const list = section || "right";
              const targets = root._barInsertionTargets(widgetId, list);
              // Two quick requests must not add the widget twice.
              return targets ? root._capturePlacementBatch(targets, null, () => root._samePlacementLists(root._barInsertionTargets(widgetId, list), targets)) : null;
            }

            function addWidgetToBar(widgetId, section) {
              var command = root.createBarWidgetInsertion(widgetId, section);
              return command ? command.submit() : false;
            }

            // Disable a plugin (compositeKey is the full key like "abc123:my-plugin" or plain "my-plugin")
            function disablePlugin(compositeKey) {
              if (!Registry.isPluginEnabled(compositeKey)) {
                Logger.w("PluginService", "Plugin already disabled:", compositeKey);
                return true;
              }

              if (root.hasOwnedPluginWorkingCopies(compositeKey)) {
                if (root._pluginReplacements[compositeKey]) {
                  return root._refusePluginOperation(compositeKey, "disable", "busy", null);
                }
                return root._requestPluginReplacement(compositeKey, "disable", null, null);
              }
              return root._disablePlugin(compositeKey);
            }

            function _disablePlugin(compositeKey) {
              Registry.setPluginEnabled(compositeKey, false);
              unloadPlugin(compositeKey, true);

              root.pluginDisabled(compositeKey);
              return true;
            }

            function _placementRemovals(rows, widgetId) {
              var edits = [];
              for (var i = rows.length - 1; i >= 0; --i) {
                if (rows[i].id === widgetId)
                  edits.push({
                               op: "remove",
                               index: i
                             });
              }
              return edits;
            }

            function createBarWidgetRemoval(widgetId) {
              var sections = ["left", "center", "right"];
              var targets = [];
              sections.forEach(function (section) {
                var edits = root._placementRemovals(Settings.data.bar.widgets[section], widgetId);
                if (edits.length)
                  targets.push({
                                 path: ["bar", "widgets", section],
                                 listAddress: [],
                                 edits: edits
                               });
              });
              root._firstPlacementMonitors(Settings.data.bar.screenOverrides).forEach(function (monitor) {
                if (!monitor.widgets)
                  return;
                sections.forEach(function (section) {
                  var edits = root._placementRemovals(monitor.widgets[section] || [], widgetId);
                  if (edits.length) {
                    var target = root._screenWidgetTarget(monitor.name, section);
                    target.edits = edits;
                    targets.push(target);
                  }
                });
              });
              return root._capturePlacementBatch(targets, function () {
                BarService.widgetsRevision++;
              });
            }

            function removeWidgetFromBar(widgetId) {
              var command = root.createBarWidgetRemoval(widgetId);
              return command ? command.submit() : false;
            }

            function createPluginDesktopRemoval(pluginId) {
              var widgetId = "plugin:" + pluginId;
              var targets = [];
              root._firstPlacementMonitors(Settings.data.desktopWidgets.monitorWidgets).forEach(function (monitor) {
                var edits = root._placementRemovals(monitor.widgets || [], widgetId);
                if (edits.length)
                  targets.push({
                                 path: ["desktopWidgets", "monitorWidgets"],
                                 listAddress: [
                                   {
                                     field: "name",
                                     equals: monitor.name
                                   },
                                   {
                                     key: "widgets"
                                   }
                                 ],
                                 edits: edits
                               });
              });
              return root._capturePlacementBatch(targets);
            }

            function removePluginDesktopWidgetsFromSettings(pluginId) {
              var command = root.createPluginDesktopRemoval(pluginId);
              return command ? command.submit() : false;
            }

            // Load plugin settings and translations before instantiating components
            // This ensures pluginApi is fully populated before being passed to createObject()
            function loadPluginData(pluginId, pluginDir, callback, operation) {
              // Load settings first
              _openSettingsOwner(pluginId, function (settings) {
                if (operation && !root._pluginLoadCurrent(pluginId, operation))
                  return;
                if (!settings) {
                  root.recordPluginError(pluginId, "settings", "Plugin settings schema or store could not be loaded; files retained");
                  callback(null, null, {});
                  return;
                }
                if (operation)
                  operation.owner = settings;
                // Then the shared state
                loadPluginState(pluginId, function (state) {
                  if (operation && !root._pluginLoadCurrent(pluginId, operation))
                    return;
                  if (state === null) {
                    root.recordPluginError(pluginId, "state", "Plugin state could not be read; file retained");
                    callback(null, null, {});
                    return;
                  }
                  // Main is not registered yet. A language change supersedes this read
                  // rather than registering an API with a mixed or already stale bundle.
                  function readInitial() {
                    const language = I18n.langCode;
                    root._readPluginTranslationBundle(pluginId, pluginDir, language, function (bundle) {
                      if (!root._pluginLoadCurrent(pluginId, operation))
                        return;
                      if (language !== I18n.langCode) {
                        readInitial();
                        return;
                      }
                      callback(settings, bundle, state);
                    });
                  }
                  readInitial();
                });
              }, pluginDir);
            }

            // Load a plugin
            function _notifyBarRegistered(pluginId, component, manifest, callback) {
              if (typeof callback !== "function")
                return;
              Qt.callLater(function () {
                if (Registry.isPluginEnabled(pluginId) && root.loadedPlugins[pluginId]?.barWidget === component && BarWidgetRegistry.getWidget("plugin:" + pluginId) === component && typeof callback === "function")
                  callback(manifest);
              });
            }

            function _pluginLoadCurrent(pluginId, operation) {
              if (root._pluginLoadGenerations[pluginId] !== operation || operation.cancelled)
                return false;
              if (operation.owner && (root._settingsOwners[pluginId] !== operation.owner || operation.owner.closed || operation.owner.status !== "Ready")) {
                root._finishPluginLoad(pluginId, operation, {
                                         status: "failed",
                                         error: {
                                           code: "plugin-owner"
                                         }
                                       });
                return false;
              }
              return true;
            }

            function _cancelledPluginLoadResult() {
              return {
                status: "failed",
                error: {
                  code: "plugin-load-cancelled"
                }
              };
            }

            function _deliverPluginLoad(pluginId, registration, result, callback) {
              try {
                // Even the preceding callback or a pluginLoaded listener can retire the
                // registration. Only this callback's own delivery can attest success.
                if (registration && root.loadedPlugins[pluginId] !== registration) {
                  callback(root._cancelledPluginLoadResult());
                  return;
                }
                callback(result || (root.pluginErrors[pluginId] ? {
                                                                    status: "failed",
                                                                    error: {
                                                                      code: "plugin-components"
                                                                    }
                                                                  } : {
                                      status: "loaded"
                                    }));
              } catch (error) {
                Logger.e("PluginService", "Plugin load callback failed:", error);
              }
            }

            function _finishPluginLoad(pluginId, operation, result, registration) {
              if (operation.done)
                return;
              operation.done = true;
              if (operation.generation && !registration) {
                root._transitionLifecycle(pluginId, {
                                            type: operation.cancelled ? "cancel" : "fail",
                                            generation: operation.generation,
                                            error: result?.error?.code
                                          });
                if (operation.registration && !operation.retirementOwnsRegistration) {
                  root.unregisterUpdateInterceptor(pluginId);
                  root._unloadRegisteredRuntime(pluginId, operation.registration, true);
                }
              }
              if (root._pluginLoads[pluginId] === operation)
                delete root._pluginLoads[pluginId];
              if (operation.startup)
                root._onPluginLoadComplete();
              var callbacks = operation.callbacks;
              operation.callbacks = [];
              Qt.callLater(function () {
                callbacks.forEach(function (callback) {
                  root._deliverPluginLoad(pluginId, registration, result, callback);
                });
              });
            }

            function _completePluginLoadPart(pluginId, operation) {
              if (!root._pluginLoadCurrent(pluginId, operation) || operation.done)
                return;
              operation.parts--;
              if (operation.parts !== 0)
                return;
              const runtimeError = root.pluginErrors[pluginId];
              const failed = runtimeError && runtimeError.entryPoint !== "sourcePolicy";
              const loaded = operation.registration;
              if (!failed) {
                root._clearPluginRuntimeError(pluginId);
                if (loaded) {
                  // Submit the matching native metadata before making this
                  // incarnation available to new placement acquisitions.
                  root.placementPolicyInputsChanged();
                  loaded.serving = true;
                  const ready = root._transitionLifecycle(pluginId, {
                                                            type: "ready",
                                                            generation: operation.generation,
                                                            runtime: loaded,
                                                            directory: operation.runtime.dir,
                                                            selections: operation.selections
                                                          });
                  if (!ready || root.lifecycleFor(pluginId) !== ready || !root._pluginLoadCurrent(pluginId, operation)) {
                    root._finishPluginLoad(pluginId, operation, root._cancelledPluginLoadResult());
                    return;
                  }
                }
                if (loaded && loaded.barWidget)
                  operation.barCallbacks.forEach(function (barCallback) {
                    root._notifyBarRegistered(pluginId, loaded.barWidget, loaded.manifest, barCallback);
                  });
                Logger.i("PluginService", "Plugin loaded:", pluginId);
                root.pluginLoaded(pluginId);
                if (root._pluginLoadCurrent(pluginId, operation))
                  root.setupPluginFileWatcher(pluginId);
              }
              root._finishPluginLoad(pluginId, operation, failed ? {
                                                                     status: "failed",
                                                                     error: {
                                                                       code: "plugin-components"
                                                                     }
                                                                   } : {
                                       status: "loaded"
                                     }, failed ? null : loaded);
            }

            function _cancelPluginLoad(pluginId) {
              var operation = root._pluginLoads[pluginId];
              delete root._pluginLoadGenerations[pluginId];
              if (!operation)
                return;
              operation.cancelled = true;
              root._finishPluginLoad(pluginId, operation, root._cancelledPluginLoadResult());
            }

            // Full-load completion is independent of the existing bar-only callback.
            // Only a request admitted by init owns startup accounting.
            function loadPlugin(pluginId, onBarRegistered, callback, startup, replacement, runtime = null, workingCopyRequest = null) {
              if (Registry.isRetired(pluginId) || Registry.unsupportedPlugins[pluginId]) {
                if (callback)
                  Qt.callLater(callback, root._cancelledPluginLoadResult());
                if (startup)
                  root._onPluginLoadComplete();
                return;
              }
              if (root._pluginReplacements[pluginId] && root._pluginReplacements[pluginId] !== replacement) {
                if (callback)
                  Qt.callLater(callback, root._cancelledPluginLoadResult());
                if (startup)
                  root._onPluginLoadComplete();
                return;
              }
              var pending = root._pluginLoads[pluginId];
              if (pending) {
                if (typeof callback === "function")
                  pending.callbacks.push(callback);
                if (typeof onBarRegistered === "function")
                  pending.barCallbacks.push(onBarRegistered);
                pending.startup = pending.startup || startup === true;
                return;
              }
              if (root.loadedPlugins[pluginId]) {
                var existing = root.loadedPlugins[pluginId];
                if (existing.barWidget)
                  root._notifyBarRegistered(pluginId, existing.barWidget, existing.manifest, onBarRegistered);
                Logger.w("PluginService", "Plugin already loaded:", pluginId);
                if (startup === true)
                  root._onPluginLoadComplete();
                if (typeof callback === "function")
                  Qt.callLater(function () {
                    root._deliverPluginLoad(pluginId, existing, null, callback);
                  });
                return;
              }

              var operation = {
                done: false,
                cancelled: false,
                owner: null,
                runtime,
                replacement,
                workingCopyRequest,
                parts: 1,
                startup: startup === true,
                callbacks: typeof callback === "function" ? [callback] : [],
                barCallbacks: typeof onBarRegistered === "function" ? [onBarRegistered] : []
              };
              root._pluginLoads[pluginId] = operation;
              root._pluginLoadGenerations[pluginId] = operation;
              if (_retiringPlugins[pluginId]) {
                _retiringPlugins[pluginId].retry = _retiringPlugins[pluginId].failed === true;
                _retiringPlugins[pluginId].callbacks.push(function (result) {
                  if (!root._pluginLoadCurrent(pluginId, operation))
                    return;
                  if (result.status === "failed")
                    root._finishPluginLoad(pluginId, operation, result);
                  else
                    root._startPluginLoad(pluginId, operation);
                });
                root._settlePluginUnload(pluginId);
                return;
              }
              root._startPluginLoad(pluginId, operation);
            }

            function _startPluginLoad(pluginId, operation) {
              const loading = root._beginRuntime(pluginId);
              if (!loading) {
                root._finishPluginLoad(pluginId, operation, root._cancelledPluginLoadResult());
                return;
              }
              operation.generation = loading.generation;
              // Keep one pair for the whole async load. Recovery can supply a serving
              // pair that deliberately differs from the installed selection.
              operation.runtime = operation.runtime || {
                manifest: Registry.getPluginManifest(pluginId),
                dir: Registry.getPluginDir(pluginId)
              };
              if (!operation.runtime.manifest) {
                Logger.e("PluginService", "Cannot load: manifest not found for:", pluginId);
                Qt.callLater(function () {
                  root._finishPluginLoad(pluginId, operation, {
                                           status: "failed",
                                           error: {
                                             code: "plugin-manifest"
                                           }
                                         });
                });
                return;
              }

              root._preflightPluginSource(pluginId, operation);
            }

            function _validPluginSourceFinding(finding) {
              return finding && typeof finding.file === "string" && finding.file !== "" && !finding.file.startsWith("/") && !/(^|\/)\.\.(\/|$)/.test(finding.file) && Number.isInteger(finding.line) && finding.line > 0 && typeof finding.route === "string" && finding.route.trim() !== "" && typeof finding.replacement === "string" && finding.replacement.trim()
                  !== "";
            }

            function _decodePluginSourceCheck(result) {
              if (result?.success === true && result.exitCode === 0 && typeof result.stdout === "string") {
                try {
                  const verdict = JSON.parse(result.stdout);
                  if (verdict?.status === "accepted" && Object.keys(verdict).length === 1)
                    return verdict;
                  if (verdict?.status === "retired-route" && Array.isArray(verdict.findings) && verdict.findings.length > 0 && verdict.findings.every(root._validPluginSourceFinding))
                    return verdict;
                } catch (_) {
                  // Missing or malformed protocol is a retryable failure, not acceptance.
                }
              }
              return {
                status: "check-error"
              };
            }

            function _preflightPluginSource(pluginId, operation) {
              if (operation.done || operation.sourceCheck || !root._pluginLoadCurrent(pluginId, operation))
                return;
              const attempt = {
                settled: false
              };
              operation.sourceCheck = attempt;
              function checked(result) {
                root._completePluginSourceCheck(pluginId, operation, attempt, result);
              }
              OwnedProcess.run(root, ["timeout", "--kill-after=2s", "10s", "python3", "-B", Quickshell.shellPath("Scripts/python/plugin-source-preflight.py"), "--root", operation.runtime.dir || ""], null, checked);
            }

            function _retiredRouteDiagnostic(key, finding) {
              return `${key}: ${finding.file}:${finding.line}: retired plugin route ${finding.route}; use ${finding.replacement}`;
            }

            function _completePluginSourceCheck(pluginId, operation, attempt, result) {
              if (attempt.settled || operation.sourceCheck !== attempt)
                return;
              attempt.settled = true;
              if (operation.done || !root._pluginLoadCurrent(pluginId, operation))
                return;
              const verdict = root._decodePluginSourceCheck(result);
              if (verdict.status === "accepted") {
                root._continuePluginLoad(pluginId, operation);
                return;
              }
              const key = root._pluginTargetSelector(pluginId);
              if (verdict.status === "retired-route" && root._retiredRouteMode === "warn") {
                for (const hit of verdict.findings)
                  Logger.w("PluginService", root._retiredRouteDiagnostic(key, hit));
                root._continuePluginLoad(pluginId, operation);
                return;
              }
              const finding = verdict.findings?.[0];
              const code = finding ? "plugin-retired-route" : "plugin-source-check-failed";
              const message = finding ? `Cannot load ${root._retiredRouteDiagnostic(key, finding)}` : `Cannot load ${key}: plugin source check failed. Check the selected files and retry loading the plugin.`;
              root.recordPluginError(pluginId, "sourcePolicy", message);
              root._finishPluginLoad(pluginId, operation, {
                                       status: "failed",
                                       error: {
                                         code,
                                         message,
                                         findings: verdict.findings || []
                                       }
                                     });
            }

            function _continuePluginLoad(pluginId, operation) {
              function dataReady(_receipt, error) {
                if (operation.done || !root._pluginLoadCurrent(pluginId, operation))
                  return;
                if (error) {
                  const presentation = OperationReporter.presentation(error);
                  root.recordPluginOperationError(pluginId, "dataDir", presentation);
                  root._finishPluginLoad(pluginId, operation, {
                                           status: "failed",
                                           error: {
                                             code: "plugin-data-directory"
                                           },
                                           outcome: error
                                         });
                  return;
                }
                root._clearPluginOperationError(pluginId, "dataDir");
                root._loadPluginRuntime(pluginId, operation);
              }
              const report = operation.replacement?.reporter || Registry.beginStoreOperation("ensure-data", pluginId);
              Registry._runInstallStore(["ensure-data", pluginId], function (receipt, error, outcome) {
                if (!operation.replacement)
                  OperationReporter.report(report, outcome);
                dataReady(receipt, error);
              }, report);
            }

            function _recordLoadEntry(operation, entryPoint, phase, status, message = "") {
              const request = operation.workingCopyRequest;
              if (!request)
                return;
              const file = operation.runtime.manifest.entryPoints?.[entryPoint] ?? "";
              const errors = message ? Receipts.diagnostics(message, operation.runtime.dir, file) : [];
              request.entries = Receipts.withEntry(request.entries, Receipts.entry(entryPoint, file, phase, status, errors));
            }

            function _compileLoadEntry(pluginId, operation, entryPoint) {
              const {
                manifest,
                dir
              } = operation.runtime;
              const selection = PluginLoader.compileNativeEntry(pluginId, manifest.entryPoints[entryPoint], dir);
              const component = selection.component;
              if (component.status === Component.Ready)
                root._recordLoadEntry(operation, entryPoint, "compile", "compiled");
              else if (component.status === Component.Error)
                root._recordLoadEntry(operation, entryPoint, "compile", "failed", component.errorString());
              else
                root._recordLoadEntry(operation, entryPoint, "compile", "pending");
              return selection;
            }

            function _loadPluginRuntime(pluginId, operation) {
              const {
                manifest,
                dir: pluginDir
              } = operation.runtime;

              Logger.i("PluginService", "Loading plugin:", pluginId);

              // Load settings and translations FIRST, then create API and instantiate components
              loadPluginData(pluginId, pluginDir, function (settings, bundle, state) {
                if (!root._pluginLoadCurrent(pluginId, operation))
                  return;
                if (!settings || root._settingsOwners[pluginId] !== settings || settings.closed || settings.status !== "Ready") {
                  root._finishPluginLoad(pluginId, operation, {
                                           status: "failed",
                                           error: {
                                             code: "plugin-owner"
                                           }
                                         });
                  return;
                }
                // Create plugin API object with pre-loaded data
                var pluginApi = createPluginAPI(pluginId, manifest, settings, bundle.primary, bundle.fallback, state, bundle.language, pluginDir);

                // Initialize plugin entry with API and manifest
                const registration = {
                  barWidget: null,
                  desktopWidget: null,
                  launcherProvider: null,
                  mainInstance: null,
                  wallpaperSelection: manifest.entryPoints?.wallpapers ? root._compileLoadEntry(pluginId, operation, "wallpapers") : null,
                  serving: false,
                  api: pluginApi,
                  manifest: manifest
                };
                operation.registration = registration;
                operation.selections = registration.wallpaperSelection ? {
                                                                           wallpapers: registration.wallpaperSelection
                                                                         } : {};

                // Keep a previous refusal visible until this revision actually loads.
                if (root.pluginErrors[pluginId]?.entryPoint !== "sourcePolicy")
                  root._clearPluginRuntimeError(pluginId);

                if (registration.wallpaperSelection?.component.status === Component.Error)
                  root.recordPluginError(pluginId, "wallpapers", registration.wallpaperSelection.component.errorString());

                // Settings and panels are presented later. Compile their entry points now
                // so their syntax/import errors are visible in Installed immediately too.
                for (const entry of ["settings", "desktopWidgetSettings", "panel"]) {
                  const file = manifest.entryPoints?.[entry];
                  if (file) {
                    const component = root._compileLoadEntry(pluginId, operation, entry).component;
                    if (component.status === Component.Error)
                      root.recordPluginError(pluginId, entry, component.errorString());
                    component.destroy();
                  }
                }

                // Load Main.qml entry point if it exists
                if (manifest.entryPoints && manifest.entryPoints.main) {
                  var mainComponent = root._compileLoadEntry(pluginId, operation, "main").component;

                  if (mainComponent.status === Component.Ready) {
                    // Get the plugin container from shell.qml (must be in graphics scene)
                    if (!root.pluginContainer) {
                      Logger.e("PluginService", "Plugin container not set. Shell must set Service.pluginContainer.");
                      root._recordLoadEntry(operation, "main", "create", "failed", "Plugin container not set");
                      root.recordPluginError(pluginId, "main", "Plugin container not set");
                      root._finishPluginLoad(pluginId, operation, {
                                               status: "failed",
                                               error: {
                                                 code: "plugin-container"
                                               }
                                             });
                      return;
                    }

                    // Instantiate Main.qml through the shared loader (records the error on failure)
                    var mainInstance = PluginLoader.createObject(pluginId, "main", mainComponent, root.pluginContainer, pluginApi, {}, function captureMainFailure(message) {
                      root._recordLoadEntry(operation, "main", "create", "failed", message);
                    });
                    if (!root._pluginLoadCurrent(pluginId, operation)) {
                      if (mainInstance)
                        mainInstance.destroy();
                      return;
                    }

                    if (mainInstance) {
                      root._recordLoadEntry(operation, "main", "create", "instantiated");
                      registration.mainInstance = mainInstance;
                      pluginApi.mainInstance = mainInstance;
                      Logger.i("PluginService", "Loaded Main.qml for plugin:", pluginId);
                    }
                  } else if (mainComponent.status === Component.Error) {
                    root.recordPluginError(pluginId, "main", mainComponent.errorString());
                  }
                }

                // Load bar widget component if provided (don't instantiate - BarWidgetRegistry will do that)
                if (manifest.entryPoints && manifest.entryPoints.barWidget) {
                  if (!root._pluginLoadCurrent(pluginId, operation))
                    return;
                  const selection = root._compileLoadEntry(pluginId, operation, "barWidget");
                  const widgetComponent = selection.component;

                  if (widgetComponent.status === Component.Ready) {
                    registration.barWidget = widgetComponent;
                    operation.selections.barWidget = selection;
                    pluginApi.barWidget = widgetComponent;

                    // Register with BarWidgetRegistry
                    var registered = BarWidgetRegistry.registerPluginSelection(pluginId, selection, manifest.metadata);
                    Logger.i("PluginService", "Loaded bar widget for plugin:", pluginId);

                    // Now that the widget is registered, bump widgetsRevision so the bar can render it
                    BarService.widgetsRevision++;
                    if (!registered) {
                      root._recordLoadEntry(operation, "barWidget", "register", "failed", "Plugin widget registration failed");
                      root.recordPluginError(pluginId, "barWidget", "Plugin widget registration failed");
                    }
                  } else if (widgetComponent.status === Component.Error) {
                    root.recordPluginError(pluginId, "barWidget", widgetComponent.errorString());
                  }
                }

                // Load desktop widget component if provided (don't instantiate - DesktopWidgetRegistry will do that)
                if (manifest.entryPoints && manifest.entryPoints.desktopWidget) {
                  if (!root._pluginLoadCurrent(pluginId, operation))
                    return;
                  const selection = root._compileLoadEntry(pluginId, operation, "desktopWidget");
                  const desktopWidgetComponent = selection.component;

                  if (desktopWidgetComponent.status === Component.Ready) {
                    registration.desktopWidget = desktopWidgetComponent;
                    operation.selections.desktopWidget = selection;
                    pluginApi.desktopWidget = desktopWidgetComponent;

                    // Register with DesktopWidgetRegistry
                    DesktopWidgetRegistry.registerPluginSelection(pluginId, selection, manifest.metadata);
                    Logger.i("PluginService", "Loaded desktop widget for plugin:", pluginId);
                  } else if (desktopWidgetComponent.status === Component.Error) {
                    root.recordPluginError(pluginId, "desktopWidget", desktopWidgetComponent.errorString());
                  }
                }

                // Load launcher provider component if provided (don't instantiate - Launcher will do that)
                if (manifest.entryPoints && manifest.entryPoints.launcherProvider) {
                  if (!root._pluginLoadCurrent(pluginId, operation))
                    return;
                  const selection = root._compileLoadEntry(pluginId, operation, "launcherProvider");
                  const launcherProviderComponent = selection.component;

                  if (launcherProviderComponent.status === Component.Ready) {
                    registration.launcherProvider = launcherProviderComponent;
                    operation.selections.launcherProvider = selection;
                    pluginApi.launcherProvider = launcherProviderComponent;

                    Logger.i("PluginService", "Loaded launcher provider for plugin:", pluginId);
                  } else if (launcherProviderComponent.status === Component.Error) {
                    root.recordPluginError(pluginId, "launcherProvider", launcherProviderComponent.errorString());
                  }
                }

                // Load control center widget component if provided
                if (manifest.entryPoints && manifest.entryPoints.controlCenterWidget) {
                  if (!root._pluginLoadCurrent(pluginId, operation))
                    return;
                  const selection = root._compileLoadEntry(pluginId, operation, "controlCenterWidget");
                  const ccWidgetComponent = selection.component;

                  if (ccWidgetComponent.status === Component.Ready) {
                    registration.controlCenterWidget = ccWidgetComponent;
                    operation.selections.controlCenterWidget = selection;
                    pluginApi.controlCenterWidget = ccWidgetComponent;

                    // Register with ControlCenterWidgetRegistry
                    ControlCenterWidgetRegistry.registerPluginSelection(pluginId, selection, manifest.metadata);
                    Logger.i("PluginService", "Loaded control center widget for plugin:", pluginId);
                  } else if (ccWidgetComponent.status === Component.Error) {
                    root.recordPluginError(pluginId, "controlCenterWidget", ccWidgetComponent.errorString());
                  }
                }

                // Load lock screen component if provided
                if (manifest.entryPoints && manifest.entryPoints.lockScreen) {
                  if (!root._pluginLoadCurrent(pluginId, operation))
                    return;
                  const selection = root._compileLoadEntry(pluginId, operation, "lockScreen");
                  const lockScreenComponent = selection.component;

                  if (lockScreenComponent.status === Component.Ready) {
                    registration.lockScreen = lockScreenComponent;
                    operation.selections.lockScreen = selection;
                    Logger.i("PluginService", "Loaded lock screen for plugin:", pluginId);
                  } else if (lockScreenComponent.status === Component.Error) {
                    root.recordPluginError(pluginId, "lockScreen", lockScreenComponent.errorString());
                  }
                }

                // Load icon set data if provided (data-only, no QML)
                if (manifest.entryPoints && manifest.entryPoints.icons) {
                  if (!root._pluginLoadCurrent(pluginId, operation))
                    return;
                  operation.parts++;
                  var iconsPath = Registry.pluginEntryPath(pluginId, manifest.entryPoints.icons, pluginDir);
                  Logger.i("PluginService", "Loading icon set for plugin:", pluginId, "from:", iconsPath);
                  OwnedProcess.run(root, ["cat", "--", iconsPath], null, function (result) {
                    if (!root._pluginLoadCurrent(pluginId, operation))
                      return;
                    try {
                      if (!result.success)
                        throw new Error(result.error);
                      var iconsData = JSON.parse(result.stdout);
                      IconRegistry.register(pluginId, iconsData, pluginDir, relPath => Registry.pluginFileUrl(pluginId, relPath, pluginDir));
                      root._recordLoadEntry(operation, "icons", "register", "registered");
                      Logger.i("PluginService", "Loaded icon set for plugin:", pluginId);
                    } catch (e) {
                      Logger.e("PluginService", "Failed to load icons.json for plugin:", pluginId, e);
                      root._recordLoadEntry(operation, "icons", "register", "failed", e.toString());
                      root.recordPluginError(pluginId, "icons", e.toString());
                    } finally {
                      root._completePluginLoadPart(pluginId, operation);
                    }
                  });
                }

                root._completePluginLoadPart(pluginId, operation);
              }, operation);
            }

            // Unload a plugin
            // preserveSettings: if true, don't remove desktop widget settings (used for hot reload)
            function unloadPlugin(pluginId, preserveSettings, callback) {
              root.unregisterUpdateInterceptor(pluginId);
              const pending = root._pluginLoads[pluginId];
              const plugin = root.loadedPlugins[pluginId] ?? pending?.registration;
              if (pending && plugin)
                pending.retirementOwnsRegistration = true;
              root._cancelPluginLoad(pluginId);
              if (_retiringPlugins[pluginId]) {
                _retiringPlugins[pluginId].retry = _retiringPlugins[pluginId].failed === true;
                if (typeof callback === "function")
                  _retiringPlugins[pluginId].callbacks.push(callback);
                root._settlePluginUnload(pluginId);
                return;
              }
              var preferences = _settingsOwners[pluginId];
              var retirement = {
                owner: preferences,
                api: plugin ? plugin.api : null,
                generation: root.lifecycleFor(pluginId).generation,
                notified: false,
                settling: false,
                callbacks: typeof callback === "function" ? [callback] : []
              };
              _retiringPlugins[pluginId] = retirement;
              root._transitionLifecycle(pluginId, {
                                          type: "retire",
                                          generation: retirement.generation
                                        });
              root.pluginPresentationInvalidated(pluginId);
              // A pending load or settings owner can need retirement without a runtime.
              if (plugin)
                root._unloadRegisteredRuntime(pluginId, plugin, preserveSettings);
              retirement.notified = true;
              root._settlePluginUnload(pluginId);
              if (plugin)
                Logger.i("PluginService", "Unloaded plugin:", pluginId);
            }

            function _unloadRegisteredRuntime(pluginId, plugin, preserveSettings) {
              Logger.i("PluginService", "Unloading plugin:", pluginId);

              // The API can outlive the subscription while preferences settle.
              plugin.api._stopWallpaperEvents();

              // Remove hot reload watcher
              removePluginFileWatcher(pluginId);

              // Unregister from BarWidgetRegistry
              if (plugin.manifest.entryPoints && plugin.manifest.entryPoints.barWidget) {
                BarWidgetRegistry.unregisterPluginWidget(pluginId);
              }

              // Unregister from DesktopWidgetRegistry
              if (plugin.manifest.entryPoints && plugin.manifest.entryPoints.desktopWidget) {
                // Only remove settings when uninstalling, not during hot reload
                if (!preserveSettings) {
                  removePluginDesktopWidgetsFromSettings(pluginId);
                }
                DesktopWidgetRegistry.unregisterPluginWidget(pluginId);
              }

              // Unregister from ControlCenterWidgetRegistry
              if (plugin.manifest.entryPoints && plugin.manifest.entryPoints.controlCenterWidget) {
                ControlCenterWidgetRegistry.unregisterPluginWidget(pluginId);
              }

              // Unregister icon set
              if (plugin.manifest.entryPoints && plugin.manifest.entryPoints.icons) {
                IconRegistry.unregister(pluginId);
              }

              // Destroy Main instance if any
              if (plugin.mainInstance) {
                plugin.mainInstance.destroy();
              }

              delete root._translationRequests[pluginId];
              plugin.wallpaperSelection?.component.destroy();
              root.pluginUnloaded(pluginId);
            }

            // Create plugin API object with pre-loaded settings and translations
            Component {
              id: settingsPreviewFactory
              PluginSettingsPreview {}
            }

            Component {
              id: pluginApiFactory
              QtObject {
                id: api
                // Plugin-specific
                required property string selectedPluginId
                required property string selectedPluginDir
                readonly property string pluginId: selectedPluginId
                readonly property string pluginDir: selectedPluginDir
                readonly property string dataDir: Registry.getPluginDataDir(selectedPluginId)
                readonly property string globalBarEdge: BarService.globalBarEdge
                readonly property PluginThemeSource.Values theme: root.nativeTheme
                readonly property Component folderBrowser: Component {
                  FolderBrowser {}
                }
                readonly property PluginWallpaperApi wallpaper: PluginWallpaperApi {
                  currentRoute: screenName => WallpaperService.getWallpaper(screenName, true)
                  snapshotRoute: () => WallpaperService.wallpaperSnapshot()
                  requestRoute: (path, target, settle) => WallpaperOutput.forwardRequest(WallpaperService.changeWallpaper, path, target, settle)
                  downloadRoute: api.downloadWallpaper
                  favoriteRoute: WallpaperService.favoriteEntryForPath
                  favoritePaths: WallpaperService.favoritePaths()
                  favoriteAppearance: Settings.data.colorSchemes.darkMode ? "dark" : "light"
                  favoriteLinkedAppearances: Settings.data.wallpaper.linkLightAndDarkWallpapers
                  setFavoriteRoute: api.setWallpaperFavorite
                }
                function downloadWallpaper(url, fileName, complete, sha256) {
                  if (sha256 === undefined)
                    return WallpaperService.downloadWallpaper(url, fileName, complete);
                  const report = Registry.beginStoreOperation("wallpaper-download", api.pluginId);
                  return WallpaperService.downloadWallpaper(url, fileName, function settled(path, ok, detail) {
                    const mismatch = detail?.code === "checksum-mismatch";
                    const outcome = {
                      ok: ok,
                      phase: "retain",
                      code: ok ? "ok" : (mismatch ? detail.code : "runtime"),
                      detail: ok ? "" : detail?.reason
                    };
                    const presentation = OperationReporter.report(report, outcome);
                    complete(path, ok, mismatch ? {
                                                    code: detail.code,
                                                    reason: I18n.tr(presentation.messageKey, presentation.params)
                                                  } : detail);
                  }, sha256);
                }
                property Connections wallpaperEvents: Connections {
                  id: wallpaperEventConnection
                  target: WallpaperService
                  function onWallpaperChanged(screenName, path) {
                    api.wallpaper.changed(screenName, path);
                  }
                  function onFavoritesChanged(path) {
                    api.wallpaper.favoritesChanged(path);
                  }
                }
                function setWallpaperFavorite(path, on): bool {
                  return api._feedbackCurrent() && WallpaperService.setFavorite(path, on, api.wallpaper.favoriteAppearance, undefined);
                }
                function _stopWallpaperEvents() {
                  wallpaperEventConnection.target = null;
                }
                function layoutFor(item: Item): var {
                  return ViewLayout.layoutFor(item);
                }
                function barPlacementFor(screenName: string): var {
                  return BarService.barPlacementFor(screenName);
                }
                function showContextMenu(item: Item, itemsOrBuilder, onTriggered, options): bool {
                  return ViewLayout.showContextMenu(api, item, itemsOrBuilder, onTriggered, options);
                }
                function openSettings(itemOrOptions, options = undefined): bool {
                  if (itemOrOptions instanceof Item)
                    return ViewLayout.openSettings(api, itemOrOptions, options);
                  return options === undefined && ViewLayout.openSettingsWithoutItem(api, itemOrOptions, PluginInstances.openPanelPresentation, root.openPluginSettingsOnCurrentScreen);
                }
                function _feedbackCurrent(): bool {
                  return root.getPluginAPI(api.pluginId) === api && root.canPresentPlugin(api.pluginId);
                }
                function _reloadOwnerCurrent(): bool {
                  return root.getPluginAPI(api.pluginId) === api && !root._retiringPlugins[api.pluginId];
                }
                readonly property PluginDetachedFeedback _detachedFeedback: PluginDetachedFeedback {
                  owner: api
                  revision: api
                  pluginId: api.pluginId
                  ownerCurrent: api._feedbackCurrent
                }
                function showToast(itemOrRequest, request = undefined): bool {
                  if (itemOrRequest instanceof Item)
                    return ViewLayout.showToast(api, itemOrRequest, request, _detachedFeedback);
                  if (request !== undefined)
                    return false;
                  const owner = api;
                  return ToastService.host.show(itemOrRequest, () => !!owner && owner._feedbackCurrent());
                }
                function showTooltip(item: Item, content, options = null): bool {
                  return ViewLayout.showTooltip(api, item, content, options, _detachedFeedback);
                }
                function updateTooltip(item: Item, content, anchor = null): bool {
                  return ViewLayout.updateTooltip(api, item, content, anchor, _detachedFeedback);
                }
                function hideTooltip(item: Item, anchor = null, options = null): bool {
                  return ViewLayout.hideTooltip(api, item, anchor, options, _detachedFeedback);
                }
                function _ownLauncherQuery(): var {
                  if (!manifest?.entryPoints?.launcherProvider)
                    return undefined;
                  const metadata = LauncherProviderRegistry.getProviderMetadata("plugin:" + pluginId);
                  return ">" + (metadata?.commandPrefix || pluginId) + " ";
                }
                function requestShellPanel(item: Item, destination: string, options): bool {
                  return ViewLayout.requestShellPanel(api, item, destination, options, _detachedFeedback);
                }
                function isShellPanelOpen(item: Item, destination: string): bool {
                  return ViewLayout.isShellPanelOpen(api, item, destination, _detachedFeedback);
                }
                function requestLauncher(itemOrRequest, requestOrCallback = undefined, onClosed = undefined): bool {
                  if (itemOrRequest instanceof Item)
                    return ViewLayout.requestLauncher(api, itemOrRequest, requestOrCallback, onClosed, _detachedFeedback);
                  if (!manifest?.entryPoints?.main || onClosed !== undefined || (requestOrCallback !== undefined && typeof requestOrCallback !== "function"))
                    return false;
                  const request = ShellRequests.launcherRequest(itemOrRequest, api._ownLauncherQuery);
                  const owner = api;
                  return !!request && root.dispatchMainShellRequest(owner, output => PanelService.requestLauncher(output, request, requestOrCallback, owner._feedbackCurrent), null, PanelService.launcherOpenOn);
                }
                function prepareCapture(itemOrCallback, callback = undefined): bool {
                  if (itemOrCallback instanceof Item)
                    return ViewLayout.prepareCapture(api, itemOrCallback, callback, _detachedFeedback);
                  if (!manifest?.entryPoints?.main || typeof itemOrCallback !== "function" || callback !== undefined)
                    return false;
                  const owner = api;
                  return root.dispatchMainShellRequest(owner, output => PanelService.prepareCapture(output, itemOrCallback, owner._feedbackCurrent), () => {
                    if (owner?._feedbackCurrent())
                      itemOrCallback(false);
                  });
                }
                function requestCalendarMonth(item: Item, options, callback): bool {
                  return ViewLayout.requestCalendarMonth(api, item, options, callback);
                }
                function requestProfileThemeReload(callback): bool {
                  const owner = api;
                  // Replacement staging suspends new requests, not receipts for the serving revision.
                  return ShellRequests.requestProfileThemeReload(manifest?.entryPoints?.main, owner._feedbackCurrent, AtmoColor.reloadFromDisk, callback, () => !!owner && owner._reloadOwnerCurrent());
                }
                property var settingsOwner: null
                property int _pendingSettingsSaves: 0
                property var _lastSettingsSave: null
                property var _settingsSaveWaiters: []
                readonly property var settingsHandle: settingsOwner ? settingsOwner.settingsScope : null
                readonly property var pluginSettings: settingsHandle ? settingsHandle.values : null
                readonly property bool settingsReady: settingsOwner !== null && !settingsOwner.closed && settingsOwner.status === "Ready"
                property var settingsPreviewOwner: null
                readonly property var settingsView: settingsPreviewOwner ? settingsPreviewOwner.values : pluginSettings
                readonly property var settingsReadOwner: settingsPreviewOwner ? settingsPreviewOwner.readOwner : settingsHandle
                property var _settingsContext: null
                readonly property var settingsContext: _settingsContext
                property var _contextLifetime: ({
                                                  alive: true
                                                })
                Component.onDestruction: _contextLifetime.alive = false
                property var manifest: ({})

                // Shared state: one object per plugin, the same for every instance
                property var state: ({})
                property bool stateLoaded: false

                // Instance references (set after loading)
                property var mainInstance: null
                property var barWidget: null
                property var desktopWidget: null
                property var launcherProvider: null
                property var controlCenterWidget: null

                // Panel state: which screen the plugin's panel is currently open on (null if closed)
                property var panelOpenScreen: null

                // IPC handlers storage
                property var ipcHandlers: ({})

                // Translation storage
                property var _translationBundle: ({
                                                    primary: {},
                                                    fallback: {},
                                                    language: ""
                                                  })
                readonly property var pluginTranslations: _translationBundle.primary
                readonly property var pluginFallbackTranslations: _translationBundle.fallback
                readonly property string currentLanguage: _translationBundle.language
                property int translationVersion: 0  // Increments after the whole bundle changes

                // Functions will be bound below
                property var saveSettings: null
                property var createSettingsEditor: null
                property var createSettingsPreview: null
                property var saveState: null
                property var getConfig: null
                property var openPanel: null
                property var closePanel: null
                property var togglePanel: null
                property var openLauncher: null
                property var closeLauncher: null
                property var toggleLauncher: null
                property var withCurrentScreen: null
                property var tr: null
                property var trp: null
                property var hasTranslation: null
              }
            }

            function createPluginAPI(pluginId, manifest, settings, translations, fallbackTranslations, state, language = I18n.langCode, pluginDir = Registry.getPluginDir(pluginId)) {
            const api = pluginApiFactory.createObject(root, {
              selectedPluginId: pluginId,
              selectedPluginDir: pluginDir
            });

            // Set manifest
            api.manifest = manifest;
            api.panelOpenScreen = Qt.binding(function () {
              return PluginInstances.panelOpenScreen(api);
            });

              api.settingsOwner = settings;
              function readContextValues(source) {
                return SettingsRead.values(source, settings && !settings.closed && settings.store ? settings.store.settingsKeys : [], function (value) {
                  return Settings.store.copyValue(value);
                });
              }
              api._settingsContext = SettingsRead.context(api._contextLifetime, function () {
                return readContextValues(api.settingsView);
              }, function () {
                  return readContextValues(api.pluginSettings);
                }, function () {
                    return root.getPluginAPI(pluginId) === api && api.settingsReady;
                  });
                    api._translationBundle = {
                      primary: translations || {},
                      fallback: fallbackTranslations || {},
                      language: language
                    };
                    // Loaded before any entry point is created (loadPluginData)
                    api.state = state || {};
                    api.stateLoaded = true;

                    // ----------------------------------------
                    // Helper function to get nested property by dot notation
                    var getNestedProperty = function (obj, path) {
                      var keys = path.split('.');
                      var current = obj;
                      for (var i = 0; i < keys.length; i++) {
                        if (current === undefined || current === null) {
                          return undefined;
                        }
                          current = current[keys[i]];
                        }
                          return current;
                        };

                          // ----------------------------------------
                          // Bind functions
                          // ----------------------------------------
                          api.saveSettings = function (callback) {
                            return root.savePluginSettings(api, api.settingsHandle, callback);
                          };

                            api.createSettingsEditor = function (fieldIntent) {
                              return root.createPluginSettingsEditor(pluginId, api, fieldIntent === true);
                            };
                              api.settingsPreviewOwner = settingsPreviewFactory.createObject(api, {
                                sourceReadOwner: Qt.binding(function () {
                                  return api.settingsHandle;
                                }),
                                sourceValue: Qt.binding(function () {
                                  return api.pluginSettings;
                                }),
                                draftFactory: function () {
                                  return root.createPluginSettingsEditor(pluginId, api);
                                },
                                currentOwner: function () {
                                  return root.getPluginAPI(pluginId) === api ? api : null;
                                }
                              });
                              api.createSettingsPreview = function (editor) {
                                return api.settingsPreviewOwner.open(editor);
                              };

                                // Writes the shared state to disk and reassigns it, so bindings on
                                // `state` (instances forward it) re-evaluate.
                                api.saveState = function () {
                                  savePluginState(pluginId, api.state);
                                  api.state = Object.assign({}, api.state);
                                };

                                  // ----------------------------------------
                                  // Two-layer plugin config: plugin-shipped config.default.json merged with
                                  // the user's sparse override at ~/.config/atmosphera/plugins/<id>/config.json
                                  // (user wins). Read-only for the shipped file; async via callback.
                                  api.getConfig = function (callback) {
                                    if (api.settingsOwner)
                                    return api.settingsOwner.snapshotConfig(callback);
                                    Qt.callLater(function () {
                                      if (typeof callback === "function")
                                      callback(null);
                                    });
                                      return false;
                                    };

                                      // ----------------------------------------
                                      api.togglePanel = function (screen, buttonItem) {
                                        return root.getPluginAPI(pluginId) === api && root.invokePluginPanel(pluginId, "toggle", screen, buttonItem);
                                      };

                                        // ----------------------------------------
                                        api.openPanel = function (screen, buttonItem) {
                                          return root.getPluginAPI(pluginId) === api && root.invokePluginPanel(pluginId, "open", screen, buttonItem);
                                        };

                                          // ----------------------------------------
                                          api.closePanel = function (screen) {
                                            return root.getPluginAPI(pluginId) === api && root.invokePluginPanel(pluginId, "close", screen);
                                          };

                                            // ----------------------------------------
                                            // Launcher provider methods
                                            // ----------------------------------------

                                            // Get the search prefix for this plugin's launcher provider
                                            var getSearchPrefix = function () {
                                              var metadata = LauncherProviderRegistry.getProviderMetadata("plugin:" + pluginId);
                                              var prefix = (metadata && metadata.commandPrefix) ? metadata.commandPrefix : pluginId;
                                              return ">" + prefix + " ";
                                            };

                                              api.openLauncher = function (screen) {
                                                // Open the launcher with this plugin's provider active
                                                if (!screen) {
                                                  Logger.w("PluginAPI", "No screen available for opening launcher");
                                                  return;
                                                }
                                                  PanelService.openLauncherWithSearch(screen, getSearchPrefix());
                                                };

                                                  api.closeLauncher = function (screen) {
                                                    // Close the launcher
                                                    if (!screen) {
                                                      Logger.w("PluginAPI", "No screen available for closing launcher");
                                                      return;
                                                    }
                                                      PanelService.closeLauncher(screen);
                                                    };

                                                      api.toggleLauncher = function (screen) {
                                                        // Toggle the launcher with this plugin's provider active
                                                        if (!screen) {
                                                          Logger.w("PluginAPI", "No screen available for toggling launcher");
                                                          return;
                                                        }
                                                          var searchPrefix = getSearchPrefix();
                                                          var searchText = PanelService.getLauncherSearchText(screen);
                                                          var isInThisMode = searchText.startsWith(searchPrefix);
                                                          if (!PanelService.isLauncherOpen(screen)) {
                                                            PanelService.openLauncherWithSearch(screen, searchPrefix);
                                                          } else if (isInThisMode) {
                                                              PanelService.closeLauncher(screen);
                                                            } else {
                                                                PanelService.setLauncherSearchText(screen, searchPrefix);
                                                              }
                                                              };

                                                                // ----------------------------------------
                                                                api.withCurrentScreen = function (callback) {
                                                                  // Detect which screen the cursor is on and call callback with that screen
                                                                  if (!root.screenDetector) {
                                                                    Logger.w("PluginAPI", "Screen detector not available, using primary screen");
                                                                    callback(Quickshell.screens[0]);
                                                                    return;
                                                                  }
                                                                    root.screenDetector.withCurrentScreen(callback);
                                                                  };

                                                                    // ----------------------------------------
                                                                    // Translation function
                                                                    api.tr = function (key, interpolations) {
                                                                      if (typeof interpolations === 'undefined') {
                                                                        interpolations = {};
                                                                      }

                                                                      const bundle = api._translationBundle;
                                                                      var translation = getNestedProperty(bundle.primary, key);

                                                                      // Fallback to English if not found in current language
                                                                      if (translation === undefined || translation === null || typeof translation !== 'string') {
                                                                        translation = getNestedProperty(bundle.fallback, key);
                                                                      }

                                                                        // Return formatted key if translation not found in any language
                                                                        if (translation === undefined || translation === null) {
                                                                          return `!!${key}!!`;
                                                                        }

                                                                          // Ensure translation is a string
                                                                          if (typeof translation !== 'string') {
                                                                            return `!!${key}!!`;
                                                                          }

                                                                            // Handle interpolations (e.g., "Hello {name}!")
                                                                            return TranslationInterpolation.interpolate(translation, interpolations);
                                                                          };

                                                                            // ----------------------------------------
                                                                            // Plural translation function
                                                                            api.trp = function (key, count, interpolations) {
                                                                              if (typeof interpolations === 'undefined') {
                                                                                interpolations = {};
                                                                              }

                                                                              // Use key for singular, key-plural for plural
                                                                              const realKey = count === 1 ? key : `${key}-plural`;

                                                                              // Merge interpolations with count
                                                                              var finalInterpolations = {
                                                                                'count': count
                                                                              };
                                                                                for (var prop in interpolations) {
                                                                                  finalInterpolations[prop] = interpolations[prop];
                                                                                }

                                                                                  // Use tr() to look up the translation
                                                                                  return api.tr(realKey, finalInterpolations);
                                                                                };

                                                                                  // ----------------------------------------
                                                                                  // Check if translation exists
                                                                                  api.hasTranslation = function (key) {
                                                                                    const bundle = api._translationBundle;
                                                                                    return getNestedProperty(bundle.primary, key) !== undefined || getNestedProperty(bundle.fallback, key) !== undefined;
                                                                                  };

                                                                                    return api;
                                                                                  }

                                                                                    Component {
                                                                                      id: translationReader
                                                                                      FileView {
                                                                                        id: reader
                                                                                        required property var finished
                                                                                        printErrors: false
                                                                                        onLoaded: {
                                                                                          let value = null;
                                                                                          try {
                                                                                            const parsed = JSON.parse(reader.text());
                                                                                            if (parsed && typeof parsed === "object" && !Array.isArray(parsed))
                                                                                              value = parsed;
                                                                                          } catch (error) {
                                                                                            Logger.w("PluginService", "Failed to parse plugin translations:", reader.path);
                                                                                          }
                                                                                          complete(value);
                                                                                        }
                                                                                        onLoadFailed: complete(null)

                                                                                        function complete(value) {
                                                                                          const deliver = reader.finished;
                                                                                          reader.destroy();
                                                                                          deliver(value);
                                                                                        }
                                                                                      }
                                                                                    }

                                                                                    function _readPluginTranslation(pluginId, pluginDir, language, callback) {
                                                                                      const reader = translationReader.createObject(root, {
                                                                                                                                      finished: callback
                                                                                                                                    });
                                                                                      reader.path = Registry.pluginFilePath(pluginId, "i18n/" + language + ".json", pluginDir);
                                                                                    }

                                                                                    function _readPluginTranslationBundle(pluginId, pluginDir, language, callback, current = null) {
                                                                                      root._readPluginTranslation(pluginId, pluginDir, language, function (primary) {
                                                                                        if (current && !current())
                                                                                          return;
                                                                                        function finish(fallback) {
                                                                                          callback({
                                                                                                     primary: primary || {},
                                                                                                     fallback: fallback || {},
                                                                                                     language: language
                                                                                                   }, primary !== null);
                                                                                        }
                                                                                        if (language === "en")
                                                                                          finish(null);
                                                                                        else
                                                                                          root._readPluginTranslation(pluginId, pluginDir, "en", finish);
                                                                                      });
                                                                                    }

                                                                                    function _refreshPluginTranslations(pluginId, fromWatcher) {
                                                                                      const plugin = root.loadedPlugins[pluginId];
                                                                                      const api = plugin?.api;
                                                                                      if (!api || root._retiringPlugins[pluginId])
                                                                                        return false;
                                                                                      const language = I18n.langCode;
                                                                                      const request = {};
                                                                                      root._translationRequests[pluginId] = request;
                                                                                      function current() {
                                                                                        return root.loadedPlugins[pluginId] === plugin && plugin.api === api && !root._retiringPlugins[pluginId] && root._translationRequests[pluginId] === request && I18n.langCode === language;
                                                                                      }
                                                                                      root._readPluginTranslationBundle(pluginId, api.pluginDir, language, function (bundle, primaryLoaded) {
                                                                                        if (!current())
                                                                                          return;
                                                                                        api._translationBundle = bundle;
                                                                                        if (!current())
                                                                                          return;
                                                                                        api.translationVersion++;
                                                                                        if (fromWatcher && primaryLoaded && current()) {
                                                                                          ToastService.showNotice(I18n.tr("panels.plugins.title"), I18n.tr("panels.plugins.translations-reloaded", {
                                                                                                                                                             name: plugin.manifest.name || pluginId
                                                                                                                                                           }));
                                                                                        }
                                                                                      }, current);
                                                                                      return true;
                                                                                    }

                                                                                    // Load the plugin's shared state (<stateDir>plugins/<key>/state.json). A missing
                                                                                    // file is an empty state. A file that is not a JSON object is renamed to
                                                                                    // state.json.corrupt-<ms> (kept, not deleted) and the state starts empty. The
                                                                                    // rename finishes before the callback, so a save cannot race it. The state is
                                                                                    // null when it is not known or a corrupt file could not be kept: a plugin that
                                                                                    // started empty would save over it.
                                                                                    function loadPluginState(pluginId, callback) {
                                                                                      var stateFile = Registry.getPluginStateFile(pluginId);
                                                                                      const buildRead = () => Qt.createQmlObject(`
      import QtQuick
      import Quickshell.Io
      Process {
        command: ["cat", "${stateFile}"]
        stdout: StdioCollector {}
      }
    `, root, "ReadState_" + Math.random().toString(36).substr(2, 9));

                                                                                      OwnedProcess.runBuilt(buildRead, function (read) {
                                                                                        if (!OwnedProcess.ranToEnd(read)) {
                                                                                          Logger.e("PluginService", "Could not read the state of", pluginId + ":", read.error);
                                                                                          callback(null);
                                                                                          return;
                                                                                        }
                                                                                        if (!read.success) {
                                                                                          // No state yet (first run)
                                                                                          callback({});
                                                                                          return;
                                                                                        }
                                                                                        var parsed = null;
                                                                                        try {
                                                                                          parsed = JSON.parse(read.stdout);
                                                                                        } catch (e) {
                                                                                          parsed = null;
                                                                                        }
                                                                                        if (parsed !== null && typeof parsed === "object" && !Array.isArray(parsed)) {
                                                                                          callback(parsed);
                                                                                          return;
                                                                                        }

                                                                                        var corruptFile = stateFile + ".corrupt-" + Date.now();
                                                                                        Logger.w("PluginService", "Plugin state file is corrupt, starting empty; kept as", corruptFile, "for", pluginId);
                                                                                        const buildMove = () => Qt.createQmlObject(`
        import QtQuick
        import Quickshell.Io
        Process {
          command: ["mv", "${stateFile}", "${corruptFile}"]
        }
      `, root, "MoveState_" + Math.random().toString(36).substr(2, 9));
                                                                                        OwnedProcess.runBuilt(buildMove, function (move) {
                                                                                          if (!move.success)
                                                                                            Logger.e("PluginService", "Could not keep the corrupt state of", pluginId + ":", move.error);
                                                                                          callback(move.success ? {} : null);
                                                                                        });
                                                                                      });
                                                                                    }

                                                                                    // Save the plugin's shared state atomically: write a temp file, then rename it
                                                                                    // over state.json. The directory is created here, on first write.
                                                                                    function savePluginState(pluginId, state) {
                                                                                      var stateFile = Registry.getPluginStateFile(pluginId);
                                                                                      var stateDirPath = stateFile.substring(0, stateFile.lastIndexOf('/'));
                                                                                      var tempFile = stateFile + ".tmp-" + Math.random().toString(36).substr(2, 9);
                                                                                      var delimiter = "PLUGIN_STATE_EOF_" + Math.random().toString(36).substr(2, 9);
                                                                                      var quote = function (path) {
                                                                                        return "'" + path.replace(/'/g, "'\\''") + "'";
                                                                                      };

                                                                                      // The heredoc body follows the first line; the rename runs only if the write succeeded
                                                                                      var writeCmd = "mkdir -p " + quote(stateDirPath) + " && cat > " + quote(tempFile) + " << '" + delimiter + "' && mv -f " + quote(tempFile) + " " + quote(stateFile) + "\n" + JSON.stringify(state || {}, null, 2) + "\n" + delimiter + "\n";

                                                                                      Logger.d("PluginService", "Saving plugin state to:", stateFile);
                                                                                      Quickshell.execDetached(["sh", "-c", writeCmd]);
                                                                                    }

                                                                                    // Selected plugin-level editor. No runtime API or file changes until Apply;
                                                                                    // loading/unloading a different API invalidates the original capture.
                                                                                    // Read facts for the plugin-level field handles, taken at the same settled
                                                                                    // generation as the draft baseline. The lower level is revealed only by the
                                                                                    // native staged removal, never by a manifest literal copied here.
                                                                                    function captureSharedSettingsFields(api) {
                                                                                      var scope = api ? api.settingsHandle : null;
                                                                                      if (!scope || !api.settingsOwner || api.settingsOwner.closed || root.getPluginAPI(api.pluginId) !== api)
                                                                                        return null;
                                                                                      var fields = Object.create(null);
                                                                                      var generations = Object.create(null);
                                                                                      for (var key of api.settingsOwner.store.settingsKeys) {
                                                                                        var info = scope.info([key]);
                                                                                        if (!Lists.settled(info))
                                                                                          return null;
                                                                                        generations[key] = info.publicationGeneration;
                                                                                        fields[key] = {
                                                                                          inheritedPresent: false,
                                                                                          overridden: info.present === true && !!info.route && info.layerId === info.route.layerId && info.sourceId === info.route.sourceId
                                                                                        };
                                                                                      }
                                                                                      return {
                                                                                        fields: fields,
                                                                                        current: function () {
                                                                                          return root.getPluginAPI(api.pluginId) === api && !!api.settingsOwner && !api.settingsOwner.closed && api.settingsHandle === scope && Object.keys(generations).every(function (key) {
                                                                                            var now = scope.info([key]);
                                                                                            return Lists.settled(now) && now.publicationGeneration === generations[key];
                                                                                          });
                                                                                        }
                                                                                      };
                                                                                    }

                                                                                    function createPluginSettingsEditor(pluginId, api, fieldIntent) {
                                                                                      if (!api || !api.settingsHandle || root.getPluginAPI(pluginId) !== api)
                                                                                        return null;
                                                                                      var fields = api.settingsOwner.store.settingsKeys;
                                                                                      var editor = preferenceEditorFactory.createObject(root, {
                                                                                                                                          fields: fields,
                                                                                                                                          writable: fields.length !== 0,
                                                                                                                                          inputScope: api.settingsHandle
                                                                                                                                        });
                                                                                      if (_pluginSettingsSettled(api)) {
                                                                                        if (!_openPluginSettings(editor, api, fieldIntent)) {
                                                                                          editor.destroy();
                                                                                          return null;
                                                                                        }
                                                                                      } else {
                                                                                        // A saved value is still on its way. The editor opens once it has landed;
                                                                                        // whenReady() tells its user, as for the editor of one placement.
                                                                                        editor.cancelOpen = _whenPluginSettingsSettle(api, function () {
                                                                                          if (!editor.closed && (root.getPluginAPI(pluginId) !== api || !root._openPluginSettings(editor, api, fieldIntent)))
                                                                                            editor.openError = "settings-editor-unavailable";
                                                                                        });
                                                                                      }
                                                                                      root.retainPluginEditor(editor, api);
                                                                                      return editor;
                                                                                    }

                                                                                    function _pluginSettingsSettled(api) {
                                                                                      return api.settingsOwner.store.settingsKeys.every(function (key) {
                                                                                        return Lists.settled(api.settingsHandle.info([key]));
                                                                                      });
                                                                                    }

                                                                                    function _openPluginSettings(editor, api, fieldIntent) {
                                                                                      var capture = fieldIntent === true ? captureSharedSettingsFields(api) : null;
                                                                                      if (fieldIntent === true && !capture)
                                                                                        return false;
                                                                                      var handle;
                                                                                      // Informational pages own a native read-only view, not an empty draft.
                                                                                      try {
                                                                                        handle = editor.writable ? api.settingsHandle.draft() : api.settingsHandle.scope([], false);
                                                                                      } catch (error) {
                                                                                        return false;
                                                                                      }
                                                                                      if (!handle)
                                                                                        return false;
                                                                                      editor.fieldCapture = capture;
                                                                                      editor.attach(handle);
                                                                                      return true;
                                                                                    }

                                                                                    // Calls back once, when every setting of the plugin has settled or its store
                                                                                    // has closed or failed. Returns a function that stops waiting.
                                                                                    function _whenPluginSettingsSettle(api, callback) {
                                                                                      var scope = api.settingsHandle;
                                                                                      var waiting = true;
                                                                                      function stop() {
                                                                                        if (!waiting)
                                                                                          return;
                                                                                        waiting = false;
                                                                                        scope.completed.disconnect(changed);
                                                                                        scope.statusChanged.disconnect(changed);
                                                                                      }
                                                                                      function changed() {
                                                                                        if (!waiting || (scope.ready && !root._pluginSettingsSettled(api)))
                                                                                          return;
                                                                                        stop();
                                                                                        callback();
                                                                                      }
                                                                                      scope.completed.connect(changed);
                                                                                      scope.statusChanged.connect(changed);
                                                                                      Qt.callLater(changed);
                                                                                      return stop;
                                                                                    }

                                                                                    // Load manifest from file
                                                                                    function loadManifest(manifestPath, callback) {
                                                                                      const buildRead = () => Qt.createQmlObject(`
      import QtQuick
      import Quickshell.Io
      Process {
        command: ["cat", "${manifestPath}"]
        stdout: StdioCollector {}
      }
    `, root, "ReadManifest_" + Date.now());

                                                                                      OwnedProcess.runBuilt(buildRead, function (read) {
                                                                                        if (read.success) {
                                                                                          try {
                                                                                            var manifest = JSON.parse(read.stdout);
                                                                                            callback(true, manifest);
                                                                                          } catch (e) {
                                                                                            Logger.e("PluginService", "Failed to parse manifest:", e);
                                                                                            callback(false, null);
                                                                                          }
                                                                                        } else {
                                                                                          Logger.e("PluginService", "Failed to read manifest at:", manifestPath);
                                                                                          callback(false, null);
                                                                                        }
                                                                                      });
                                                                                    }

                                                                                    function findAvailablePlugin(key) {
                                                                                      return root.availablePlugins.find(row => row.key === key) || null;
                                                                                    }

                                                                                    // IPC selectors round-trip without changing the Registry's install keys.
                                                                                    // No source uses the reserved "local" qualifier.
                                                                                    function _pluginTargetSelector(key) {
                                                                                      return key.includes(":") ? key : "local:" + key;
                                                                                    }

                                                                                    function resolvePluginTarget(id, includeAvailable, includePendingUninstalls = false) {
                                                                                      const candidates = new Set(Registry.getAllInstalledPluginIds());
                                                                                      if (includePendingUninstalls) {
                                                                                        for (const key of Registry.getPendingPluginUninstalls())
                                                                                          candidates.add(key);
                                                                                      }
                                                                                      if (includeAvailable) {
                                                                                        for (const row of root.availablePlugins)
                                                                                          candidates.add(row.key);
                                                                                      }
                                                                                      const exact = id.includes(":");
                                                                                      const matches = Array.from(candidates).filter(key => exact ? root._pluginTargetSelector(key) === id : Registry.parseCompositeKey(key).pluginId === id);
                                                                                      return {
                                                                                        key: matches.length === 1 ? matches[0] : null,
                                                                                        choices: matches.length > 1 ? matches.map(key => root._pluginTargetSelector(key)).sort() : []
                                                                                      };
                                                                                    }

                                                                                    function listPluginTargets() {
                                                                                      const installed = Registry.getAllInstalledPluginIds();
                                                                                      return installed.map(key => {
                                                                                        const manifest = Registry.getPluginManifest(key);
                                                                                        return {
                                                                                          id: root._pluginTargetSelector(key),
                                                                                          name: manifest.name || "",
                                                                                          version: manifest.version || "",
                                                                                          enabled: Registry.isPluginEnabled(key),
                                                                                          downloaded: true
                                                                                        };
                                                                                      }).concat(root.availablePlugins.filter(row => !row.downloaded).map(row => ({
                                                                                        id: root._pluginTargetSelector(row.key),
                                                                                        name: row.name || "",
                                                                                        version: row.version || "",
                                                                                        enabled: row.enabled,
                                                                                        downloaded: row.downloaded
                                                                                      })));
                                                                                    }

                                                                                      // Startup can notify/auto-update; a manual action always requests freshness.
                                                                                      property bool _isStartupCheck: false

                                                                                      function checkForUpdates() {
                                                                                      root.updateCheckResult = null;
                                                                                      root.refreshAvailablePlugins(true);
                                                                                    }

                                                                                      // Perform the actual update check
                                                                                      function performUpdateCheck() {
                                                                                      var updates = {};
                                                                                      var pendingUpdates = {};
                                                                                      var installedIds = Registry.getAllInstalledPluginIds();

                                                                                      Logger.d("PluginService", "Checking", installedIds.length, "installed plugins against", root.availablePlugins.length, "available plugins");

                                                                                      for (var i = 0; i < installedIds.length; i++) {
                                                                                      var pluginId = installedIds[i];
                                                                                      if (Registry.unsupportedPlugins[pluginId])
                                                                                      continue;
                                                                                      var installedManifest = Registry.getPluginManifest(pluginId);
                                                                                      var availablePlugin = findAvailablePlugin(pluginId);

                                                                                      if (installedManifest && availablePlugin) {
                                                                                      var currentVersion = installedManifest.version;
                                                                                      var availableVersion = availablePlugin.version;

                                                                                      Logger.d("PluginService", "Comparing", pluginId + ":", currentVersion, "vs", availableVersion);

                                                                                      // Compare versions
                                                                                      if (compareVersions(availableVersion, currentVersion) > 0) {
                                                                                      // Check if the available version is compatible via the single gate.
                                                                                      // Pending records carry track + requiredVersion for messaging.
                                                                                      var availCompat = root.checkPluginCompatibility(availablePlugin);
                                                                                      if (!availCompat.compatible) {
                                                                                      Logger.d("PluginService", "Pending update for", pluginId + ": requires", availCompat.track, "v" + availCompat.requiredVersion);
                                                                                      pendingUpdates[pluginId] = {
                                                                                      currentVersion: currentVersion,
                                                                                      availableVersion: availableVersion,
                                                                                      track: availCompat.track,
                                                                                      requiredVersion: availCompat.requiredVersion
                                                                                    };
                                                                                      continue;
                                                                                    }

                                                                                      updates[pluginId] = {
                                                                                      currentVersion: currentVersion,
                                                                                      availableVersion: availableVersion
                                                                                    };
                                                                                      Logger.i("PluginService", "Update available for", pluginId + ":", currentVersion, "→", availableVersion);
                                                                                    }
                                                                                    } else if (installedManifest && !availablePlugin) {
                                                                                      Logger.d("PluginService", "Plugin", pluginId, "not found in available plugins (might be from disabled source)");
                                                                                    }
                                                                                    }

                                                                                      root.pluginUpdates = updates;
                                                                                      root.pluginUpdatesPending = pendingUpdates;
                                                                                      var updateCount = Object.keys(updates).length;
                                                                                      var pendingCount = Object.keys(pendingUpdates).length;
                                                                                      var updatesDescription = Object.keys(updates).map(function (pluginId) {
                                                                                      return pluginId + ": " + updates[pluginId].currentVersion + " → " + updates[pluginId].availableVersion;
                                                                                    }).join("\n");

                                                                                      if (updateCount > 0) {
                                                                                      Logger.i("PluginService", updateCount, "plugin update(s) available");

                                                                                      if (Settings.data.plugins.notifyUpdates) {
                                                                                      ToastService.showNotice(I18n.tr("panels.plugins.title"), I18n.trp("panels.plugins.update-available", updateCount) + "\n\n" + updatesDescription, "plugin", 5000, I18n.tr("panels.plugins.open-plugins-tab"), function () {
                                                                                      // Open settings panel to Plugins tab on the screen where the cursor is
                                                                                      if (root.screenDetector) {
                                                                                      root.screenDetector.withCurrentScreen(function (screen) {
                                                                                      var panel = PanelService.getPanel("settingsPanel", screen);
                                                                                      if (panel) {
                                                                                      panel.requestedTab = SettingsPanel.Tab.Plugins;
                                                                                      panel.open();
                                                                                    }
                                                                                    });
                                                                                    } else {
                                                                                      // Fallback to primary screen if screen detector is not available
                                                                                      var panel = PanelService.getPanel("settingsPanel", Quickshell.screens[0]);
                                                                                      if (panel) {
                                                                                      panel.requestedTab = SettingsPanel.Tab.Plugins;
                                                                                      panel.open();
                                                                                    }
                                                                                    }
                                                                                    });
                                                                                    }
                                                                                    } else if (pendingCount > 0) {
                                                                                      Logger.i("PluginService", pendingCount, "plugin update(s) pending (require newer Noctalia)");
                                                                                    } else {
                                                                                      Logger.i("PluginService", "All installed plugins are up to date");
                                                                                    }

                                                                                      // Auto-update on startup if enabled
                                                                                      if (root._isStartupCheck && Settings.data.plugins.autoUpdate && updateCount > 0) {
                                                                                      Logger.i("PluginService", "Auto-updating", updateCount, "plugin(s)");
                                                                                      updateAllPlugins();
                                                                                    }

                                                                                      root._isStartupCheck = false;
                                                                                    }

                                                                                      property bool updatingAllPlugins: false

                                                                                      // Both Settings and startup run independent source lanes. All network work
                                                                                      // for a lane settles before it can start replacing any of its plugins.
                                                                                      function updateAllPlugins(callback) {
                                                                                      if (root.updatingAllPlugins)
                                                                                      return false;
                                                                                      root.updatingAllPlugins = true;
                                                                                      const pluginIds = Object.keys(root.pluginUpdates);
                                                                                      const statuses = [];
                                                                                      const report = Registry.beginStoreOperation("update-all", "");
                                                                                      const bySource = new Map();
                                                                                      function finish() {
                                                                                      const summary = OperationReporter.batchSummary(statuses);
                                                                                      root.updatingAllPlugins = false;
                                                                                      OperationReporter.report(report, {
                                                                                      ok: summary.failed === 0,
                                                                                      code: summary.failed ? "batch-partial" : "ok",
                                                                                      phase: "complete",
                                                                                      detail: JSON.stringify(summary)
                                                                                    });
                                                                                      if (summary.failed)
                                                                                      ToastService.showError(I18n.tr("panels.plugins.title"), I18n.tr("panels.plugins.update-all-summary", summary));
                                                                                      else
                                                                                      ToastService.showNotice(I18n.tr("panels.plugins.title"), I18n.tr("panels.plugins.update-all-summary", summary));
                                                                                      if (callback)
                                                                                      callback(summary);
                                                                                    }
                                                                                      function settle(status) {
                                                                                      statuses.push(status);
                                                                                      if (statuses.length === pluginIds.length)
                                                                                      finish();
                                                                                    }
                                                                                      for (const key of pluginIds) {
                                                                                      const row = root.findAvailablePlugin(key);
                                                                                      if (!row) {
                                                                                      root._refusePluginOperation(key, "update", "not-found", function (_success, _presentation, result) {
                                                                                      settle(result.status);
                                                                                    });
                                                                                      continue;
                                                                                    }
                                                                                      const url = row.source.url;
                                                                                      const laneKey = JSON.stringify([url, row.snapshot]);
                                                                                      if (!bySource.has(laneKey))
                                                                                      bySource.set(laneKey, {
                                                                                      source: row.source,
                                                                                      snapshot: row.snapshot,
                                                                                      rows: []
                                                                                    });
                                                                                      bySource.get(laneKey).rows.push(row);
                                                                                    }
                                                                                      if (!pluginIds.length)
                                                                                      finish();
                                                                                      else
                                                                                      bySource.forEach(lane => root._updateSourceLane(lane, settle));
                                                                                      return true;
                                                                                    }

                                                                                      function _updateSourceLane(lane, settle) {
                                                                                      const source = lane.source;
                                                                                      const pending = new Map();
                                                                                      for (const {
                                                                                      key,
                                                                                      version
                                                                                    } of lane.rows) {
                                                                                      const resume = callback => pending.set(key, callback);
                                                                                      root._requestPluginReplacement(key, "update", source.url, function (result) {
                                                                                      settle(result.status);
                                                                                      if (pending.delete(key))
                                                                                      Qt.callLater(updateNext);
                                                                                    }, null, lane.snapshot, resume, version);
                                                                                    }
                                                                                      if (!pending.size)
                                                                                      return;
                                                                                      let rows = [];
                                                                                      function updateNext() {
                                                                                      const row = rows.shift();
                                                                                      if (row)
                                                                                      pending.get(row.key)(row.outcome, null);
                                                                                    }
                                                                                      const report = Registry.beginSourceStoreOperation("update-source", source.url);
                                                                                      Registry.stagePluginSource(source.url, lane.snapshot, Array.from(pending.keys()), function (staged, error, outcome) {
                                                                                      const presentation = OperationReporter.report(report, outcome);
                                                                                      if (error) {
                                                                                      root._reportPluginOperationFailure(source.name, presentation);
                                                                                      pending.forEach(resume => resume(null, presentation));
                                                                                      return;
                                                                                    }
                                                                                      rows = staged;
                                                                                      updateNext();
                                                                                    }, report);
                                                                                    }

                                                                                      // Simple version comparison (semantic versioning x.y.z)
                                                                                      // Compare two PLUGIN MANIFEST versions. Both operands must be clean "x.y.z" —
                                                                                      // guaranteed by Registry.validateManifest (/^\d+\.\d+\.\d+$/). Do NOT pass
                                                                                      // shell/product versions: those come from git describe or the packaged VERSION file,
                                                                                      // may carry a "v" prefix or git metadata, and `parseInt(x) || 0` silently substitutes
                                                                                      // 0 for the unparseable segment. Use Version.compareVersions for those.
                                                                                      function compareVersions(a, b) {
                                                                                      var aParts = a.split('.').map(function (x) {
                                                                                      return parseInt(x) || 0;
                                                                                    });
                                                                                      var bParts = b.split('.').map(function (x) {
                                                                                      return parseInt(x) || 0;
                                                                                    });

                                                                                      for (var i = 0; i < 3; i++) {
                                                                                      var aNum = aParts[i] || 0;
                                                                                      var bNum = bParts[i] || 0;
                                                                                      if (aNum > bNum)
                                                                                      return 1;
                                                                                      if (aNum < bNum)
                                                                                      return -1;
                                                                                    }
                                                                                      return 0;
                                                                                    }

                                                                                      // Update a plugin to the latest version
                                                                                      function updatePlugin(pluginId, callback) {
                                                                                      var availablePlugin = findAvailablePlugin(pluginId);
                                                                                      if (!availablePlugin) {
                                                                                      return root._refusePluginOperation(pluginId, "update", "not-found", callback);
                                                                                    }
                                                                                      return root._requestPluginReplacement(pluginId, "update", availablePlugin.source.url, function (result) {
                                                                                      if (typeof callback === "function")
                                                                                      callback(result.status === "completed", result.status === "completed" ? null : result.presentation, result);
                                                                                    }, null, availablePlugin.snapshot, null, availablePlugin.version);
                                                                                    }

                                                                                      function rollbackPlugin(pluginId) {
                                                                                      if (!Registry.previousVersions[pluginId])
                                                                                      return false;
                                                                                      return root._requestPluginReplacement(pluginId, "rollback", null, null);
                                                                                    }

                                                                                      // Presentations own their close/dirty policy; a replacement waits until
                                                                                      // each host releases its presentation before tearing down runtime APIs.
                                                                                      property var _pluginPresentations: Object.create(null)

                                                                                      function canPresentPlugin(pluginId) {
                                                                                      return !root._retiringPlugins[pluginId] && !root._pluginReplacements[pluginId] && !!root.getPluginAPI(pluginId);
                                                                                    }

                                                                                      function registerPluginPresentation(pluginId, close) {
                                                                                      if (!root.canPresentPlugin(pluginId))
                                                                                      return null;
                                                                                      var list = root._pluginPresentations[pluginId] || (root._pluginPresentations[pluginId] = []);
                                                                                      list.push(close);
                                                                                      return function () {
                                                                                      var i = list.indexOf(close);
                                                                                      if (i >= 0)
                                                                                      list.splice(i, 1);
                                                                                      if (!list.length) {
                                                                                      delete root._pluginPresentations[pluginId];
                                                                                      const op = root._pluginReplacements[pluginId];
                                                                                      if (op?.phase === "presentations")
                                                                                      Qt.callLater(root._retirePluginRuntime, pluginId, op);
                                                                                    }
                                                                                    };
                                                                                    }

                                                                                      function _finishPluginReplacement(pluginId, operation, result) {
                                                                                      if (root._pluginReplacements[pluginId] !== operation)
                                                                                      return;
                                                                                      const outcome = OperationReporter.replacementOutcome(result, operation.phase);
                                                                                      result.presentation = result.sourcePresentation || OperationReporter.report(operation.reporter, outcome);
                                                                                      if (outcome.ok)
                                                                                      root._clearPluginOperationError(pluginId, operation.kind);
                                                                                      delete root._pluginReplacements[pluginId];
                                                                                      Qt.callLater(root._drivePluginCaptures);
                                                                                      if (operation.workingCopy)
                                                                                      root._completeWorkingCopy(operation.callback, result.status === "completed" ? null : result.error?.code || "plugin-working-copy-failed", operation.workingCopy.request, Receipts.replacementOutcome(result));
                                                                                      if (operation.kind === "install") {
                                                                                      var pending = Object.assign({}, root.installingPlugins);
                                                                                      delete pending[pluginId];
                                                                                      root.installingPlugins = pending;
                                                                                    }
                                                                                      if (result.status === "failed") {
                                                                                      if (!operation.workingCopy && !operation.teardownFailed && (!root.pluginErrors[pluginId] || !operation.published))
                                                                                      root.recordPluginOperationError(pluginId, operation.kind, result.presentation);
                                                                                      if (!result.sourcePresentation)
                                                                                      root._reportPluginOperationFailure(operation.name, result.presentation);
                                                                                    } else if (operation.kind === "reload" && result.status === "unchanged") {
                                                                                      ToastService.showNotice(I18n.tr("panels.plugins.title"), I18n.tr("panels.plugins.reload-unchanged", {
                                                                                      name: operation.name,
                                                                                      version: result.version
                                                                                    }));
                                                                                    } else if (operation.kind === "reload" && result.status === "completed") {
                                                                                      root.pluginReloaded(pluginId);
                                                                                      ToastService.showNotice(I18n.tr("panels.plugins.title"), I18n.tr("panels.plugins.hot-reloaded", {
                                                                                      name: operation.name
                                                                                    }));
                                                                                    }
                                                                                      if (operation.callback && !operation.workingCopy)
                                                                                      Qt.callLater(operation.callback, OperationReporter.publicResult(result.status, result.presentation));
                                                                                    }

                                                                                      function _replacementFailed(pluginId, operation, outcome) {
                                                                                      root._finishPluginReplacement(pluginId, operation, {
                                                                                      status: "failed",
                                                                                      outcome: typeof outcome === "object" ? outcome : null,
                                                                                      error: {
                                                                                      code: typeof outcome === "object" ? outcome.code : outcome
                                                                                    }
                                                                                    });
                                                                                    }

                                                                                      function _reportPluginOperationFailure(name, presentation) {
                                                                                      ToastService.showError(I18n.tr("panels.plugins.title"), I18n.tr("panels.plugins.operation-failed", {
                                                                                      name,
                                                                                      error: root.pluginOperationMessage(presentation)
                                                                                    }));
                                                                                    }

                                                                                      function pluginOperationMessage(presentation) {
                                                                                      return presentation?.messageKey ? I18n.tr(presentation.messageKey, presentation.params) : "";
                                                                                    }

                                                                                      function _refusePluginOperation(pluginId, kind, code, callback) {
                                                                                      const outcome = {
                                                                                      ok: false,
                                                                                      code,
                                                                                      phase: "admission",
                                                                                      detail: ""
                                                                                    };
                                                                                      const presentation = OperationReporter.report(Registry.beginStoreOperation(kind, pluginId), outcome);
                                                                                      root._reportPluginOperationFailure(Registry.getPluginManifest(pluginId)?.name || pluginId, presentation);
                                                                                      if (callback)
                                                                                      Qt.callLater(callback, false, presentation, {
                                                                                      status: "failed",
                                                                                      presentation
                                                                                    });
                                                                                      return false;
                                                                                    }

                                                                                      function _requestPluginReplacement(pluginId, kind, sourceUrl, callback, workingCopy = null, sourceSnapshot = null, stageTogether = null, advertisedVersion = null) {
                                                                                      if (root._pluginReplacements[pluginId]) {
                                                                                      if (workingCopy)
                                                                                      return root._completeWorkingCopy(callback, "plugin-replacement-in-progress", workingCopy.request, "refused");
                                                                                      return root._refusePluginOperation(pluginId, kind, "busy", function (success, presentation, result) {
                                                                                      if (callback)
                                                                                      callback(result);
                                                                                    });
                                                                                    }
                                                                                      const manifest = Registry.getPluginManifest(pluginId);
                                                                                      if (kind === "update" && (!sourceSnapshot || !manifest?.version || typeof advertisedVersion !== "string" || root.compareVersions(advertisedVersion, manifest.version) <= 0))
                                                                                      return root._refusePluginOperation(pluginId, kind, "version-mismatch", function (_success, _presentation, result) {
                                                                                      if (callback)
                                                                                      callback(result);
                                                                                    });
                                                                                      const operation = {
                                                                                      reporter: stageTogether ? null : Registry.beginStoreOperation(kind, pluginId),
                                                                                      kind: kind,
                                                                                      sourceUrl: sourceUrl,
                                                                                      callback: callback,
                                                                                      phase: "prepare",
                                                                                      name: manifest?.name || pluginId,
                                                                                      version: null,
                                                                                      published: false,
                                                                                      workingCopy: workingCopy
                                                                                    };
                                                                                      root._pluginReplacements[pluginId] = operation;
                                                                                      root.pluginPresentationInvalidated(pluginId);
                                                                                      if (kind === "disable" || kind === "remove") {
                                                                                      root._releaseOwnedWorkingCopies(pluginId, operation, function () {
                                                                                      if (kind === "disable") {
                                                                                      root._disablePlugin(pluginId);
                                                                                      root._finishPluginReplacement(pluginId, operation, {
                                                                                      status: "completed"
                                                                                    });
                                                                                    } else {
                                                                                      root._retirePluginPresentations(pluginId, operation);
                                                                                    }
                                                                                    });
                                                                                      return true;
                                                                                    }
                                                                                      if (kind === "install") {
                                                                                      var pending = Object.assign({}, root.installingPlugins);
                                                                                      pending[pluginId] = true;
                                                                                      root.installingPlugins = pending;
                                                                                    }
                                                                                      const developmentReload = kind === "reload" && sourceUrl?.startsWith("file://") && sourceUrl !== Registry.builtinSourceUrl;
                                                                                      if (kind === "install" || kind === "update" || developmentReload) {
                                                                                      function staged(outcome, sourcePresentation) {
                                                                                      if (root._pluginReplacements[pluginId] !== operation)
                                                                                      return;
                                                                                      if (sourcePresentation) {
                                                                                      root._finishPluginReplacement(pluginId, operation, {
                                                                                      status: "failed",
                                                                                      sourcePresentation
                                                                                    });
                                                                                      return;
                                                                                    }
                                                                                      if (!operation.reporter)
                                                                                      operation.reporter = Registry.beginStoreOperation(kind, pluginId);
                                                                                      if (!outcome.ok) {
                                                                                      root._replacementFailed(pluginId, operation, outcome);
                                                                                      return;
                                                                                    }
                                                                                      operation.reporter.outcomes.push(outcome);
                                                                                      const candidate = outcome.value;
                                                                                      if (kind === "update" && candidate.version !== advertisedVersion) {
                                                                                      root._replacementFailed(pluginId, operation, {
                                                                                      ok: false,
                                                                                      code: "version-mismatch",
                                                                                      phase: "stage",
                                                                                      detail: "Expected catalog version " + advertisedVersion + ", got " + candidate.version
                                                                                    });
                                                                                      return;
                                                                                    }
                                                                                      const compatible = root.checkPluginCompatibility(candidate);
                                                                                      if (!compatible.compatible) {
                                                                                      root._replacementFailed(pluginId, operation, {
                                                                                      ok: false,
                                                                                      code: "incompatible-" + compatible.track,
                                                                                      phase: "admission",
                                                                                      detail: "",
                                                                                      plugin: candidate.name,
                                                                                      version: compatible.requiredVersion
                                                                                    });
                                                                                      return;
                                                                                    }
                                                                                      if (developmentReload && candidate.version === manifest?.version) {
                                                                                      // An unchanged selection is a no-op only when it already has
                                                                                      // a healthy runtime. Otherwise retry loading the selected bytes
                                                                                      // through retirement, without publishing the same version again.
                                                                                      const runtime = root.loadedPlugins[pluginId];
                                                                                      if (runtime?.manifest === manifest && !root._pluginLoads[pluginId] && !root._retiringPlugins[pluginId] && !root.hasPluginError(pluginId)) {
                                                                                      root._finishPluginReplacement(pluginId, operation, {
                                                                                      status: "unchanged",
                                                                                      version: candidate.version
                                                                                    });
                                                                                      return;
                                                                                    }
                                                                                      root._retirePluginPresentations(pluginId, operation);
                                                                                    } else {
                                                                                      operation.version = candidate.version;
                                                                                      root._preparePluginVersionChange(pluginId, operation, candidate.version);
                                                                                    }
                                                                                    }
                                                                                      if (stageTogether)
                                                                                      stageTogether(staged);
                                                                                      else
                                                                                      Registry.stagePluginSource(sourceUrl, sourceSnapshot, [pluginId], function (rows, error) {
                                                                                      staged(error || rows[0].outcome, null);
                                                                                    }, operation.reporter);
                                                                                    } else {
                                                                                      root._preparePluginVersionChange(pluginId, operation, kind === "rollback" ? Registry.previousVersions[pluginId] : null);
                                                                                    }
                                                                                      return true;
                                                                                    }

                                                                                      function _preparePluginVersionChange(pluginId, operation, newVersion) {
                                                                                      const claim = root._claimPluginUpdate(pluginId, newVersion);
                                                                                      if (claim)
                                                                                      root._publishPluginReplacement(pluginId, operation, claim);
                                                                                      else
                                                                                      root._retirePluginPresentations(pluginId, operation);
                                                                                    }

                                                                                      function _retirePluginPresentations(pluginId, operation) {
                                                                                      operation.phase = "presentations";
                                                                                      const close = (root._pluginPresentations[pluginId] || []).slice();
                                                                                      if (!close.length)
                                                                                      root._retirePluginRuntime(pluginId, operation);
                                                                                      else
                                                                                      close.forEach(closePresentation => closePresentation());
                                                                                    }

                                                                                      function _retirePluginRuntime(pluginId, operation) {
                                                                                      if (root._pluginReplacements[pluginId] !== operation || operation.phase !== "presentations")
                                                                                      return;
                                                                                      operation.phase = "retire";
                                                                                      BarService.destroyPluginWidgetInstances(pluginId);
                                                                                      root.unloadPlugin(pluginId, true, function (result) {
                                                                                      if (result.status === "failed") {
                                                                                      root._finishPluginReplacement(pluginId, operation, result);
                                                                                      return;
                                                                                    }
                                                                                      root._publishPluginReplacement(pluginId, operation, null);
                                                                                    });
                                                                                    }

                                                                                      function _publishPluginReplacement(pluginId, operation, claim) {
                                                                                      operation.phase = "publish";
                                                                                      if (operation.kind === "reload" && !operation.version) {
                                                                                      const copy = operation.workingCopy;
                                                                                      if (copy)
                                                                                      Registry.selectPluginWorkingCopy(pluginId, copy.dir, copy.owner);
                                                                                      root._loadSelectedVersion(pluginId, operation);
                                                                                      return;
                                                                                    }
                                                                                      const args = operation.version ? ["activate", pluginId, operation.version, operation.sourceUrl === Registry.builtinSourceUrl ? "builtin" : ""] : [operation.kind, pluginId];
                                                                                      const capture = claim ? root._reservePluginCapture(pluginId, claim) : null;
                                                                                      if (capture)
                                                                                      args.push(capture.token, String(Quickshell.processId), claim.oldVersion, operation.version || Registry.previousVersions[pluginId]);
                                                                                      Registry._runInstallStore(args, function (receipt, error) {
                                                                                      if (error) {
                                                                                      // A failed operation may already have changed the disk selection
                                                                                      // (e.g. uninstall with pending data cleanup). Never restore or
                                                                                      // load from a stale manifest. A claimed
                                                                                      // operation still has its working-copy runtime and never reloads it.
                                                                                      const readArgs = capture ? ["read", pluginId, capture.token] : ["read", pluginId];
                                                                                      Registry._runInstallStore(readArgs, function (selected, readError) {
                                                                                      if (readError) {
                                                                                      root._replacementFailed(pluginId, operation, error);
                                                                                      if (capture)
                                                                                      capture.publishing = false; // Retry the unread receipt in the reserved slot.
                                                                                      return;
                                                                                    }
                                                                                      if (selected.capture) {
                                                                                      root._completePluginPublication(pluginId, operation, selected, capture);
                                                                                      return;
                                                                                    }
                                                                                      root._publishPluginSelection(pluginId, operation, selected);
                                                                                      const failure = {
                                                                                      status: "failed",
                                                                                      outcome: error,
                                                                                      error: {
                                                                                      code: error.code
                                                                                    }
                                                                                    };
                                                                                      if (capture) {
                                                                                      delete root._pluginCaptures[capture.token];
                                                                                      root._finishPluginReplacement(pluginId, operation, failure);
                                                                                    } else {
                                                                                      root._loadSelectedVersion(pluginId, operation, failure);
                                                                                    }
                                                                                    }, operation.reporter);
                                                                                      return;
                                                                                    }
                                                                                      root._completePluginPublication(pluginId, operation, receipt, capture);
                                                                                    }, operation.reporter);
                                                                                    }

                                                                                      function _completePluginPublication(pluginId, operation, receipt, capture) {
                                                                                      operation.published = true;
                                                                                      root._publishPluginSelection(pluginId, operation, receipt);
                                                                                      if (root.pluginErrors[pluginId]?.entryPoint !== "sourcePolicy")
                                                                                      root.clearPluginError(pluginId);
                                                                                      else
                                                                                      root._clearPluginOperationError(pluginId);
                                                                                      if (operation.kind === "update" && root.pluginUpdates[pluginId] && root.compareVersions(root.pluginUpdates[pluginId].availableVersion, receipt.manifest.version) <= 0) {
                                                                                      var updates = Object.assign({}, root.pluginUpdates);
                                                                                      delete updates[pluginId];
                                                                                      root.pluginUpdates = updates;
                                                                                    }
                                                                                      if (capture) {
                                                                                      // Release serialization before notifying so the owner can serve
                                                                                      // a new working-copy directory with the normal replacement API.
                                                                                      capture.publishing = false;
                                                                                      capture.receipt = receipt.capture;
                                                                                      if (!capture.receipt)
                                                                                      delete root._pluginCaptures[capture.token];
                                                                                      root._finishPluginReplacement(pluginId, operation, {
                                                                                      status: "completed"
                                                                                    });
                                                                                    } else {
                                                                                      root._loadSelectedVersion(pluginId, operation);
                                                                                    }
                                                                                    }

                                                                                      function _publishPluginSelection(pluginId, operation, receipt) {
                                                                                      if (!receipt.manifest)
                                                                                      root._forgetPluginCaptures(pluginId);
                                                                                      Registry.publishInstall(pluginId, receipt, operation.kind === "install" && receipt.manifest ? operation.sourceUrl : undefined);
                                                                                    }

                                                                                      function cancelPluginRetirement(pluginId) {
                                                                                      const operation = root._pluginReplacements[pluginId];
                                                                                      if (operation?.phase === "presentations")
                                                                                      root._finishPluginReplacement(pluginId, operation, {
                                                                                      status: "cancelled",
                                                                                      error: {
                                                                                      code: "cancelled"
                                                                                    }
                                                                                    });
                                                                                    }

                                                                                      function _loadSelectedVersion(pluginId, operation, failure, runtime = null) {
                                                                                      operation.phase = "load";
                                                                                      if (!Registry.isPluginDownloaded(pluginId) || !Registry.isPluginEnabled(pluginId)) {
                                                                                      if (operation.workingCopy && !failure) {
                                                                                      root._restoreWorkingCopy(pluginId, operation);
                                                                                      root._replacementFailed(pluginId, operation, "plugin-not-enabled");
                                                                                      return;
                                                                                    }
                                                                                      root._finishPluginReplacement(pluginId, operation, failure || {
                                                                                      status: "completed"
                                                                                    });
                                                                                      return;
                                                                                    }
                                                                                      root.loadPlugin(pluginId, null, function (result) {
                                                                                      if (result.status === "loaded") {
                                                                                      root._finishPluginReplacement(pluginId, operation, failure || {
                                                                                      status: "completed"
                                                                                    });
                                                                                      return;
                                                                                    }
                                                                                      // A partially loaded new version must not leave runtime surfaces up.
                                                                                      // Installed versions retain the failed selection. Working copies
                                                                                      // restore their previous selection before reporting failure.
                                                                                      root.unloadPlugin(pluginId, true, function (retired) {
                                                                                      if (operation.workingCopy && !failure) {
                                                                                      root._restoreWorkingCopy(pluginId, operation);
                                                                                      if (retired.status !== "failed") {
                                                                                      root._loadSelectedVersion(pluginId, operation, result, operation.workingCopy.previousRuntime);
                                                                                      return;
                                                                                    }
                                                                                    }
                                                                                      root._finishPluginReplacement(pluginId, operation, failure || result);
                                                                                    });
                                                                                    }, false, operation, runtime, failure ? null : operation.workingCopy?.request);
                                                                                    }

                                                                                      function _restoreWorkingCopy(pluginId, operation) {
                                                                                      const previous = operation.workingCopy.previous;
                                                                                      Registry.selectPluginWorkingCopy(pluginId, previous?.dir || "", previous?.owner || "");
                                                                                    }

                                                                                      // Get plugin API for a loaded plugin
                                                                                      function getPluginAPI(pluginId) {
                                                                                      return root.lifecycleFor(pluginId).api ?? null;
                                                                                    }

                                                                                      // Check if plugin is loaded
                                                                                      function isPluginLoaded(pluginId) {
                                                                                      return !!root.loadedPlugins[pluginId];
                                                                                    }

                                                                                      // Entry point for every plugin panel operation. A base API is a service,
                                                                                      // not a selection; a supplied instance API must still belong to this load.
                                                                                      function invokePluginPanel(pluginId, operation, screen, buttonItem, instanceApi) {
                                                                                      if (operation !== "close" && !root.canPresentPlugin(pluginId))
                                                                                      return false;
                                                                                      const record = root.lifecycleFor(pluginId);
                                                                                      if (!record.runtime?.manifest?.entryPoints?.panel || !["open", "toggle", "close"].includes(operation))
                                                                                      return false;

                                                                                      const base = record.api;
                                                                                      function dispatch(output) {
                                                                                      if (!output || !root.isPluginCurrent(pluginId, record.generation))
                                                                                      return false;
                                                                                      var target = instanceApi;
                                                                                      if (target) {
                                                                                      if (!PluginInstances.ownsInvocationApi(base, target))
                                                                                      return false;
                                                                                    } else {
                                                                                      target = PluginInstances.latestInvocationApi(base);
                                                                                    }
                                                                                      if (!target && operation === "close")
                                                                                      return false;
                                                                                      return root._presentPluginPanel(operation, output, buttonItem, base, target);
                                                                                    }

                                                                                      if (screen)
                                                                                      return dispatch(screen);
                                                                                      if (!root.screenDetector)
                                                                                      return false;
                                                                                      // Its open panel can still close on a screen where panels may no longer open.
                                                                                      // Look for the same invocation as dispatch, which may have changed until the screen is known.
                                                                                      root.screenDetector.withCurrentScreen(current => {
                                                                                      const target = instanceApi || PluginInstances.latestInvocationApi(base);
                                                                                      dispatch(root.screenDetector.resolveScreen(current, operation !== "open" && root.pluginPanelOpenOn(current, target)));
                                                                                    }, true);
                                                                                      return true;
                                                                                    }

                                                                                      function pluginPanelOpenOn(screen, target): bool {
                                                                                      return !!target && ["pluginPanel1", "pluginPanel2"].some(name => {
                                                                                      const panel = PanelService.getPanel(name, screen, false);
                                                                                      return panel?.currentPluginApi === target && panel.isPanelOpen && !panel.isClosing;
                                                                                    });
                                                                                    }

                                                                                      function _presentPluginPanel(operation, screen, buttonItem, base, target) {
                                                                                      var slots = [PanelService.getPanel("pluginPanel1", screen, false), PanelService.getPanel("pluginPanel2", screen, false)].filter(Boolean);
                                                                                      var matching = target ? slots.find(panel => panel.currentPluginApi === target) : null;
                                                                                      var showing = matching?.isPanelOpen && !matching.isClosing;
                                                                                      if (operation === "close" || (operation === "toggle" && showing))
                                                                                      return !!showing && matching.close() !== false;
                                                                                      if (showing)
                                                                                      return true;

                                                                                      // Examine every slot for an exact match before choosing any free slot.
                                                                                      var slot = matching || slots.find(panel => panel.currentPluginId === "") || slots.find(panel => !panel.isPanelOpen) || slots[0];
                                                                                      if (!slot)
                                                                                      return false;

                                                                                      // An instance can move to another output, but cannot own two hosts.
                                                                                      var oldHost = target?.panelHost;
                                                                                      if (oldHost && oldHost !== slot && oldHost.closeImmediately() === false)
                                                                                      return false;
                                                                                      if (slot.isPanelOpen && slot.closeImmediately() === false)
                                                                                      return false;

                                                                                      target = target || PluginInstances.createInvocationApi(base);
                                                                                      if (!target)
                                                                                      return false;
                                                                                      return slot.presentInstance(target, buttonItem);
                                                                                    }

                                                                                      // ----- Error tracking functions -----

                                                                                      function recordPluginOperationError(pluginId, entryPoint, presentation) {
                                                                                      const errors = Object.assign({}, root._pluginOperationErrors);
                                                                                      errors[pluginId] = {
                                                                                      presentation,
                                                                                      error: root.pluginOperationMessage(presentation),
                                                                                      entryPoint,
                                                                                      timestamp: new Date()
                                                                                    };
                                                                                      root._pluginOperationErrors = errors;
                                                                                    }

                                                                                      function recordPluginError(pluginId, entryPoint, errorMessage) {
                                                                                      var errors = Object.assign({}, root.pluginErrors);
                                                                                      errors[pluginId] = {
                                                                                      error: errorMessage,
                                                                                      entryPoint: entryPoint,
                                                                                      timestamp: new Date()
                                                                                    };
                                                                                      root.pluginErrors = errors;
                                                                                      root.pluginLoadError(pluginId, entryPoint, errorMessage);
                                                                                      Logger.e("PluginService", "Plugin load error [" + pluginId + "/" + entryPoint + "]:", errorMessage);
                                                                                    }

                                                                                      function _clearPluginRuntimeError(pluginId) {
                                                                                      if (pluginId in root.pluginErrors) {
                                                                                      var errors = Object.assign({}, root.pluginErrors);
                                                                                      delete errors[pluginId];
                                                                                      root.pluginErrors = errors;
                                                                                    }
                                                                                    }

                                                                                      function clearPluginError(pluginId) {
                                                                                      root._clearPluginRuntimeError(pluginId);
                                                                                      root._clearPluginOperationError(pluginId);
                                                                                    }

                                                                                      function _clearPluginOperationError(pluginId, entryPoint = null) {
                                                                                      const error = root._pluginOperationErrors[pluginId];
                                                                                      if (error && (entryPoint === null || error.entryPoint === entryPoint)) {
                                                                                      const errors = Object.assign({}, root._pluginOperationErrors);
                                                                                      delete errors[pluginId];
                                                                                      root._pluginOperationErrors = errors;
                                                                                    }
                                                                                    }

                                                                                      function getPluginError(pluginId) {
                                                                                      return root.pluginErrors[pluginId] || root._pluginOperationErrors[pluginId] || null;
                                                                                    }

                                                                                      function hasPluginError(pluginId) {
                                                                                      return !!root.getPluginError(pluginId);
                                                                                    }

                                                                                      // ----- Hot reload functions -----

                                                                                      // Set up file watcher for a plugin directory
                                                                                      function setupPluginFileWatcher(pluginId) {
                                                                                      if (!isPluginHotReloadEnabled(pluginId)) {
                                                                                      return;
                                                                                    }

                                                                                      // Don't create duplicate watchers
                                                                                      if (root.pluginFileWatchers[pluginId]) {
                                                                                      return;
                                                                                    }

                                                                                      var manifest = Registry.getPluginManifest(pluginId);
                                                                                      if (!manifest) {
                                                                                      return;
                                                                                    }

                                                                                      // Watch the install (or development catalog), not immutable revisions.
                                                                                      var pluginDir = Registry.getInstalledPluginDir(pluginId);

                                                                                      const source = Registry.getPluginSourceUrl(pluginId);
                                                                                      if (source?.startsWith("file://"))
                                                                                      pluginDir = source.substring(7) + "/" + manifest.id;

                                                                                      // Create a debounce timer for this plugin
                                                                                      var debounceTimer = Qt.createQmlObject(`
      import QtQuick
      Timer {
        property string targetPluginId: ""
        property var reloadCallback: null
        interval: 500
        repeat: false
        onTriggered: {
          if (reloadCallback) reloadCallback(targetPluginId);
        }
      }
    `, root, "HotReloadDebounce_" + pluginId);

                                                                                      // Set properties after creation to pass the callback
                                                                                      debounceTimer.targetPluginId = pluginId;
                                                                                      debounceTimer.reloadCallback = root.reloadPlugin;

                                                                                      // Watch the manifest file - changes here indicate plugin updates
                                                                                      var manifestWatcher = Qt.createQmlObject(`
      import Quickshell.Io
      FileView {
        path: "${Registry.pluginFilePath(pluginId, "manifest.json", pluginDir)}"
        watchChanges: true
      }
    `, root, "ManifestWatcher_" + pluginId);

                                                                                      var watchers = [manifestWatcher];

                                                                                      // Scan the installed directory (or local development source) for QML and JS, following symlinks.
                                                                                      var qmlWatcher = Qt.createQmlObject(`
        import QtQuick
        import Quickshell.Io

        import qs.Commons

        Item {
            id: root
            signal fileChanged();

            Process {
                command: [ "sh", "-c", "find -L ${pluginDir} -name '*.qml' -o -name '*.js'" ]
                running: true
                stdout: SplitParser {
                    splitMarker: "\n"
                    onRead: line => {
                        fileWatcher.createObject(root, { path: Qt.resolvedUrl(line) });
                    }
                }
            }

            Component {
                id: fileWatcher
                FileView {
                    watchChanges: true

                    onFileChanged: {
                        root.fileChanged();
                    }
                }
            }

        }
    `, root, "QmlWatcher_" + pluginId);
                                                                                      watchers.push(qmlWatcher);

                                                                                      // Connect all watchers to the debounce timer
                                                                                      for (var j = 0; j < watchers.length; j++) {
                                                                                      watchers[j].fileChanged.connect(function () {
                                                                                      debounceTimer.restart();
                                                                                    });
                                                                                    }

                                                                                      // Create a separate debounce timer for translation reloads (lighter weight)
                                                                                      var translationDebounceTimer = Qt.createQmlObject(`
      import QtQuick
      Timer {
        property string targetPluginId: ""
        property var reloadCallback: null
        interval: 300
        repeat: false
        onTriggered: {
          if (reloadCallback) reloadCallback(targetPluginId);
        }
      }
    `, root, "TranslationReloadDebounce_" + pluginId);

                                                                                      translationDebounceTimer.targetPluginId = pluginId;
                                                                                      translationDebounceTimer.reloadCallback = root.reloadPluginTranslations;

                                                                                      // Watch the current language's translation file
                                                                                      var translationWatcher = createTranslationWatcher(pluginId, pluginDir, I18n.langCode, translationDebounceTimer);

                                                                                      root.pluginFileWatchers[pluginId] = {
                                                                                      watchers: watchers,
                                                                                      debounceTimer: debounceTimer,
                                                                                      translationWatcher: translationWatcher,
                                                                                      translationDebounceTimer: translationDebounceTimer,
                                                                                      pluginDir: pluginDir
                                                                                    };

                                                                                      Logger.d("PluginService", "Set up hot reload watcher for plugin:", pluginId, "(including translations)");
                                                                                    }

                                                                                      // Create a translation file watcher for a specific language
                                                                                      function createTranslationWatcher(pluginId, pluginDir, language, debounceTimer) {
                                                                                      var translationFile = Registry.pluginFilePath(pluginId, "i18n/" + language + ".json", pluginDir);

                                                                                      var watcher = Qt.createQmlObject(`
      import Quickshell.Io
      FileView {
        path: "${translationFile}"
        watchChanges: true
      }
    `, root, "TranslationWatcher_" + pluginId + "_" + language);

                                                                                      watcher.fileChanged.connect(function () {
                                                                                      if (language === I18n.langCode && root.pluginFileWatchers[pluginId]?.translationWatcher === watcher)
                                                                                      debounceTimer.restart();
                                                                                    });

                                                                                      Logger.d("PluginService", "Watching translation file:", translationFile);
                                                                                      return watcher;
                                                                                    }

                                                                                      // Update translation watchers when language changes
                                                                                      function updateTranslationWatchers() {
                                                                                      for (var pluginId in root.pluginFileWatchers) {
                                                                                      var watcherData = root.pluginFileWatchers[pluginId];
                                                                                      if (!watcherData || !watcherData.translationDebounceTimer)
                                                                                      continue;

                                                                                      watcherData.translationDebounceTimer.stop();
                                                                                      // Destroy old translation watcher
                                                                                      if (watcherData.translationWatcher) {
                                                                                      watcherData.translationWatcher.destroy();
                                                                                    }

                                                                                      // Create new watcher for current language
                                                                                      watcherData.translationWatcher = createTranslationWatcher(pluginId, watcherData.pluginDir, I18n.langCode, watcherData.translationDebounceTimer);
                                                                                    }
                                                                                      Logger.d("PluginService", "Updated translation watchers for language:", I18n.langCode);
                                                                                    }

                                                                                      // Remove file watcher for a plugin
                                                                                      function removePluginFileWatcher(pluginId) {
                                                                                      var watcherData = root.pluginFileWatchers[pluginId];
                                                                                      if (!watcherData) {
                                                                                      return;
                                                                                    }

                                                                                      // Destroy all watchers
                                                                                      if (watcherData.watchers) {
                                                                                      for (var i = 0; i < watcherData.watchers.length; i++) {
                                                                                      if (watcherData.watchers[i]) {
                                                                                      watcherData.watchers[i].destroy();
                                                                                    }
                                                                                    }
                                                                                    }

                                                                                      // Destroy debounce timer
                                                                                      if (watcherData.debounceTimer) {
                                                                                      watcherData.debounceTimer.destroy();
                                                                                    }

                                                                                      // Destroy translation watcher
                                                                                      if (watcherData.translationWatcher) {
                                                                                      watcherData.translationWatcher.destroy();
                                                                                    }

                                                                                      // Destroy translation debounce timer
                                                                                      if (watcherData.translationDebounceTimer) {
                                                                                      watcherData.translationDebounceTimer.destroy();
                                                                                    }

                                                                                      delete root.pluginFileWatchers[pluginId];
                                                                                      Logger.d("PluginService", "Removed hot reload watcher for plugin:", pluginId);
                                                                                    }

                                                                                      // Reload a plugin (hot reload)
                                                                                      function reloadPlugin(pluginId, callback) {
                                                                                      if (!Registry.isPluginEnabled(pluginId)) {
                                                                                      Logger.w("PluginService", "Cannot reload: plugin not loaded:", pluginId);
                                                                                      if (typeof callback === "function")
                                                                                      Qt.callLater(function () {
                                                                                      callback({
                                                                                      status: "failed",
                                                                                      error: {
                                                                                      code: "plugin-not-loaded"
                                                                                    }
                                                                                    });
                                                                                    });
                                                                                      return false;
                                                                                    }

                                                                                      var manifest = Registry.getPluginManifest(pluginId);
                                                                                      if (!manifest) {
                                                                                      Logger.e("PluginService", "Cannot reload: manifest not found for:", pluginId);
                                                                                      if (typeof callback === "function")
                                                                                      Qt.callLater(function () {
                                                                                      callback({
                                                                                      status: "failed",
                                                                                      error: {
                                                                                      code: "plugin-manifest"
                                                                                    }
                                                                                    });
                                                                                    });
                                                                                      return false;
                                                                                    }

                                                                                      return root._requestPluginReplacement(pluginId, "reload", Registry.getPluginSourceUrl(pluginId), callback);
                                                                                    }

                                                                                      // Hot reload only translations for a plugin (lightweight, no component reload)
                                                                                      function reloadPluginTranslations(pluginId) {
                                                                                      return root._refreshPluginTranslations(pluginId, true);
                                                                                    }

                                                                                      // Check if a certain plugin has hot reload enabled
                                                                                      function isPluginHotReloadEnabled(pluginId) {
                                                                                      return root.pluginHotReloadEnabled.indexOf(pluginId) !== -1;
                                                                                    }

                                                                                      // Toggle the hot reload state of a certain plugin
                                                                                      function togglePluginHotReload(pluginId) {
                                                                                      const index = root.pluginHotReloadEnabled.indexOf(pluginId);
                                                                                      if (index === -1) {
                                                                                      root.pluginHotReloadEnabled.push(pluginId);
                                                                                      setupPluginFileWatcher(pluginId);
                                                                                      Logger.i("PluginService", "Hot reload enabled for plugin:", pluginId);
                                                                                    } else {
                                                                                      root.pluginHotReloadEnabled.splice(index, 1);
                                                                                      removePluginFileWatcher(pluginId);
                                                                                      Logger.i("PluginService", "Hot reload disabled for plugin:", pluginId);
                                                                                    }
                                                                                    }
                                                                                    }
