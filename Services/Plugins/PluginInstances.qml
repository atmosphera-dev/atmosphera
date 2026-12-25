pragma Singleton
import ConfigQml 1.0
import QtQuick
import Quickshell
import "../../Helpers/BarLists.js" as BarLists
import "../../Helpers/SettingsListCommands.js" as Lists
import "PluginContract.js" as PluginContract
import "PluginLifecycle.js" as Lifecycle
import qs.Commons
import qs.Services.Plugins

// Placement addressing and handle lifetime only. Native overlays own live
// values, sparse differences, row mapping, revisions and persistence.
Singleton {
  id: root
  property SettingsWidgetPolicies widgetPolicies: null
  property var _cache: Object.create(null)
  property var _retiring: []
  property real _spawnSequence: 0
  property int invocationRevision: 0
  // Presentation invalidation only; never a capture/conflict generation.
  property int revision: 0
  Component {
    id: apiFactory
    PluginInstanceApi {}
  }
  Component {
    id: editorFactory
    PluginPreferenceEditor {}
  }
  Connections {
    target: Settings
    function onEffectiveSettingsChanged(section) {
      if (["bar", "controlCenter", "desktopWidgets"].indexOf(section) !== -1)
        Qt.callLater(root._invalidatePlacements);
    }
  }
  Connections {
    target: Service
    function onPluginSaveCoverageChanged() {
      for (var record of root._retiring) {
        if (record.failed)
          root._drain(record, null, false);
      }
    }
  }
  function _invalidatePlacements() {
    // An open failure has no runtime token to observe. Release only when the
    // address no longer contains this plugin; never infer identity from ID
    // equality for an API that did acquire a native token.
    for (var record of Object.values(_cache)) {
      var api = record.api;
      if (api.placement && api._openError && entryFor(api.placement)?.id !== "plugin:" + api.pluginId)
        _retire(record);
    }
    revision++;
  }
  function barList(screenName) {
    return !screenName || Settings.getBarWidgetsForScreen(screenName) === Settings.data.bar.widgets ? BarLists.SHARED : BarLists.ownList(screenName);
  }
  function apiFor(pluginKey, placement) {
    const record = Service.lifecycleFor(pluginKey);
    return _placementApi(record, placement);
  }

  function resolveEntry(pluginKey, entryPoint, placement, instanceApi) {
    const record = Service.lifecycleFor(pluginKey);
    const entry = Lifecycle.resolve(record, {
                                      entryPoint
                                    });
    if (!entry)
      return null;
    const api = placement ? _placementApi(record, placement) : instanceApi ?? record.api;
    if (!api || (api.base ?? api) !== record.api)
      return null;
    return {
      key: pluginKey,
      generation: entry.generation,
      selection: entry.selection,
      api
    };
  }

  function ownsResolvedEntry(entryPoint, entry) {
    if (!entry)
      return false;
    const current = Lifecycle.resolve(Service.lifecycleFor(entry.key), {
                                        entryPoint,
                                        generation: entry.generation
                                      });
    return !!current && current.api === (entry.api?.base ?? entry.api) && current.selection === entry.selection;
  }

  // Whether a running plugin still has this place, also while its API there is
  // being replaced.
  function holdsPlace(pluginKey, placement) {
    return Service.lifecycleFor(pluginKey).phase === "ready" && entryFor(placement)?.id === "plugin:" + pluginKey;
  }

  function _placementApi(record, placement) {
    void root.revision;
    const policyCurrent = !widgetPolicies || widgetPolicies.isCurrent(placement?.kind);
    var base = !widgetPolicies || record.runtime?.serving ? record.api : null;
    var selected = address(placement);
    if (!base || !selected || entryFor(placement)?.id !== "plugin:" + base.pluginId)
      return null;
    var generation = Settings.store.info(selected.path).publicationGeneration;
    var key = _cacheKey(base, placement);
    var cached = _cache[key];
    // An open failure is terminal for this input. Re-evaluation (including
    // our own retirement notification) cannot authorize another open.
    if (cached && cached.base === base && !cached.api._placementReplaced && (!cached.api._openError || cached.openGeneration === generation))
      return cached.api;
    if (!policyCurrent)
      return null;
    if (cached)
      _retire(cached);
    var api = apiFactory.createObject(root, {
                                        base: base,
                                        placement: Lists.copy(placement)
                                      });
    if (!api)
      return null;
    var handle = _remember(key, base, api, 0);
    handle.openGeneration = generation;
    api._placementReplacedChanged.connect(function () {
      if (api._placementReplaced)
        root._retire(handle);
    });
    api._openErrorChanged.connect(function () {
      if (api._openError && entryFor(api.placement)?.id !== "plugin:" + api.pluginId)
        root._retire(handle);
    });
    return api;
  }
  function _cacheKey(base, placement) {
    return JSON.stringify([base.pluginId, placement?.kind, placement?.list, placement?.section, placement?.screenName, placement?.index]);
  }
  function _remember(key, base, api, sequence) {
    var record = {
      key: key,
      base: base,
      api: api,
      sequence: sequence,
      waiters: [],
      phase: "active",
      failed: false,
      retry: false
    };
    _cache[key] = record;
    Qt.callLater(root._invalidateInvocations);
    return record;
  }
  function _invalidateInvocations() {
    invocationRevision++;
  }
  function _recordFor(api) {
    if (!api || !api.base)
      return null;
    var record = _cache[_cacheKey(api.base, api.placement)];
    return record?.api === api ? record : null;
  }
  function noteSpawnedView(api) {
    var record = _recordFor(api);
    if (!record || record.sequence !== 0)
      return;
    record.sequence = ++_spawnSequence;
    invocationRevision++;
  }
  function ownsInvocationApi(base, api) {
    return !!(_recordFor(api) && api.base === base && !api.settingsError && PluginContract.placementReady(api) && (!api.placement || entryFor(api.placement)?.id === "plugin:" + api.pluginId));
  }
  // A control center entry survives dismissing its container. A placement
  // remains live while its native mapping is current, not while it is drawn.
  // Looking at placement settings alone does not spawn a placed instance.
  function latestInvocationApi(base) {
    return _latestApi(base, record => record.sequence > 0);
  }
  function panelOpenScreen(base) {
    // Preserve Main's compatibility view of presentation without letting it
    // influence invocation selection. Prefer the newest hosted instance.
    return _latestApi(base, record => !!record.api.panelHost)?.panelOpenScreen ?? null;
  }
  function openPanelPresentation(base) {
    const api = _latestApi(base, function ownsOpenPanel(record) {
      const host = record.api.panelHost;
      return host?.currentPluginApi === record.api && host._pluginPresentation.available;
    });
    return api?.panelHost?._pluginPresentation ?? null;
  }
  function _latestApi(base, matches) {
    void invocationRevision;
    void revision;
    var newest = null;
    for (var record of Object.values(_cache)) {
      if (record.base !== base || !ownsInvocationApi(base, record.api) || !matches(record))
        continue;
      if (!newest || record.sequence > newest.sequence)
        newest = record;
    }
    return newest?.api ?? null;
  }
  function createInvocationApi(base) {
    var key = _cacheKey(base, null);
    var cached = _cache[key];
    if (cached?.base === base)
      return cached.api;
    if (cached)
      _retire(cached);
    var api = apiFactory.createObject(root, {
                                        base: base
                                      });
    if (api)
      _remember(key, base, api, ++_spawnSequence);
    return api;
  }
  function _retire(record) {
    if (_cache[record.key] !== record)
      return;
    delete _cache[record.key];
    _retiring.push(record);
    record.phase = "retired";
    record.api._retired = true;
    Qt.callLater(root._invalidatePlacements);
    Qt.callLater(root._invalidateInvocations);
    // Leave the native delivery stack before changing presentation or lifetime.
    Qt.callLater(function () {
      if (record.phase === "retired")
        root._drain(record, null, false);
    });
  }
  function _finishDrain(record, result) {
    var callbacks = record.waiters;
    record.waiters = [];
    callbacks.forEach(callback => callback(result));
  }
  function _drain(record, callback, retry) {
    if (record.phase === "released") {
      if (callback)
        callback({
                   status: "nothing_to_save"
                 });
      return;
    }
    if (callback)
      record.waiters.push(callback);
    if (record.phase === "destroying")
      return;
    record.retry = record.retry || retry === true;
    if (record.phase === "settling")
      return;
    record.phase = "settling";
    var retryNow = record.retry;
    record.retry = false;
    var host = record.api.panelHost;
    if (host?.currentPluginApi === record.api)
      host.closeImmediately();
    Service.waitForPluginSaves(record.api, function (result) {
      if (result.status === "failed") {
        record.phase = "retired";
        if (record.retry) {
          root._drain(record, null, true);
          return;
        }
        record.failed = true;
        root._finishDrain(record, result);
        return;
      }
      record.phase = "destroying";
      record.api.Component.destruction.connect(function () {
        Qt.callLater(function () {
          record.phase = "released";
          root._retiring = root._retiring.filter(candidate => candidate !== record);
          root._finishDrain(record, result);
        });
      });
      record.api.destroy();
    }, retryNow);
  }
  function settlePlugin(pluginKey, callback, retry) {
    for (var record of Object.values(_cache)) {
      if (record.base.pluginId === pluginKey)
        _retire(record);
    }
    var records = _retiring.filter(record => record.base.pluginId === pluginKey);
    function next(index) {
      if (index === records.length) {
        callback({
                   status: "nothing_to_save"
                 });
        return;
      }
      root._drain(records[index], function (result) {
        if (result.status === "failed")
          callback(result);
        else
          next(index + 1);
      }, retry);
    }
    next(0);
  }
  function address(placement) {
    if (!placement || !Number.isSafeInteger(placement.index) || placement.index < 0)
      return null;
    var result;
    if (placement.kind === "bar" && placement.list === BarLists.SHARED && ["left", "center", "right"].indexOf(placement.section) !== -1)
      return {
        path: ["bar", "widgets", placement.section],
        entry: [
          {
            index: placement.index
          }
        ]
      };
    if (placement.kind === "controlCenter" && ["left", "right"].indexOf(placement.section) !== -1)
      return {
        path: ["controlCenter", "shortcuts", placement.section],
        entry: [
          {
            index: placement.index
          }
        ]
      };
    var monitors;
    var name;
    if (placement.kind === "bar" && ["left", "center", "right"].indexOf(placement.section) !== -1) {
      monitors = Settings.data.bar.screenOverrides;
      name = BarLists.outputOf(placement.list);
      result = {
        path: ["bar", "screenOverrides"],
        entry: []
      };
    } else if (placement.kind === "desktop") {
      monitors = Settings.data.desktopWidgets.monitorWidgets;
      name = placement.screenName;
      result = {
        path: ["desktopWidgets", "monitorWidgets"],
        entry: []
      };
    } else
      return null;
    for (var i = 0; i < monitors.length; ++i) {
      if (monitors[i].name !== name)
        continue;
      result.entry = [
            {
              index: i
            },
            {
              key: "widgets"
            }
          ];
      if (placement.kind === "bar")
        result.entry.push({
                            key: placement.section
                          });
      result.entry.push({
                          index: placement.index
                        });
      return result;
    }
    return null;
  }
  function entryFor(placement) {
    var selected = address(placement);
    if (!selected)
      return null;
    var value = Settings.data;
    for (var segment of selected.path)
      value = value[segment];
    for (var selector of selected.entry) {
      if (value === null || value === undefined)
        return null;
      value = Object.prototype.hasOwnProperty.call(selector, "index") ? value[selector.index] : value[selector.key];
    }
    return value || null;
  }
  // Read facts only: no values here are later submitted to a writer. Capture
  // the same displayed leaf generation and settled base that openOverlay uses.
  function captureSettingsFields(base, placement) {
    var selected = address(placement);
    var scope = base ? base.settingsHandle : null;
    if (!selected || !scope || !base.settingsOwner || base.settingsOwner.closed || Service.getPluginAPI(base.pluginId) !== base)
      return null;
    var main = Settings.store;
    var ownerInfo = main.info(selected.path);
    if (!Lists.settled(ownerInfo))
      return null;
    var entry = entryFor(placement);
    if (!entry || entry.id !== "plugin:" + base.pluginId)
      return null;
    var fields = Object.create(null);
    var generations = Object.create(null);
    var overrides = entry.instanceSettings || Object.create(null);
    for (var key of base.settingsOwner.store.settingsKeys) {
      var info = scope.info([key]);
      if (!Lists.settled(info))
        return null;
      generations[key] = info.publicationGeneration;
      fields[key] = {
        inheritedPresent: info.present,
        overridden: Object.prototype.hasOwnProperty.call(overrides, key)
      };
      if (info.present)
        fields[key].inheritedValue = main.copyValue(scope.values[key]);
    }
    return {
      fields: fields,
      current: function () {
        return Service.getPluginAPI(base.pluginId) === base && !base.settingsOwner.closed && main.info(selected.path).publicationGeneration === ownerInfo.publicationGeneration && Lists.settled(main.info(selected.path)) && Object.keys(generations).every(function (key) {
          var now = scope.info([key]);
          return Lists.settled(now) && now.publicationGeneration === generations[key];
        });
      }
    };
  }
  function _open(base, placement, mode, callback, previewBase, captureFields, capturedAddress) {
    var active = true;
    var submitted = false;
    var scope = previewBase || (base ? base.settingsHandle : null);
    var main = Settings.store;
    const generation = base ? Service.lifecycleFor(base.pluginId).generation : null;
    // A placement belongs to the displayed publication at the request boundary.
    // Waiting for settled input must not recapture a different row at this index.
    var selected = capturedAddress?.address ?? address(placement);
    var ownerGeneration = capturedAddress?.generation ?? (selected ? main.info(selected.path).publicationGeneration : null);
    function disconnect() {
      main.completed.disconnect(attempt);
      main.statusChanged.disconnect(attempt);
      Service.pluginLifecycleChanged.disconnect(lifecycleChanged);
      if (scope) {
        scope.completed.disconnect(attempt);
        scope.statusChanged.disconnect(attempt);
      }
    }
    function lifecycleChanged(pluginKey) {
      if (pluginKey === base?.pluginId)
        attempt();
    }
    function attempt() {
      if (!active || submitted)
        return;
      if (!scope || !Service.isPluginCurrent(base.pluginId, generation) || Service.getPluginAPI(base.pluginId) !== base || !base.settingsOwner || base.settingsOwner.closed) {
        active = false;
        disconnect();
        callback({
                   status: "failed",
                   error: {
                     code: "overlay-owner"
                   }
                 });
        return;
      }
      if (main.status === ConfigStore.Error || main.status === ConfigStore.Closed || main.status === ConfigStore.Closing || scope.status === ConfigStore.Error || scope.status === ConfigStore.Closed || scope.status === ConfigStore.Closing) {
        active = false;
        disconnect();
        callback({
                   status: "failed",
                   error: {
                     code: "overlay-owner"
                   }
                 });
        return;
      }
      if (!main.ready)
        return;
      if (!selected) {
        active = false;
        disconnect();
        callback({
                   status: "failed",
                   error: {
                     code: "overlay-identity"
                   }
                 });
        return;
      }
      if (!Lists.settled(main.info(selected.path)) || !base.settingsOwner.store.settingsKeys.every(function (key) {
        return Lists.settled(scope.info([key]));
      }))
        return;
      if (main.info(selected.path).publicationGeneration !== ownerGeneration) {
        active = false;
        disconnect();
        callback({
                   status: "failed",
                   error: {
                     code: "overlay-identity"
                   }
                 });
        return;
      }
      submitted = true;
      disconnect();
      var capture = captureFields ? captureSettingsFields(base, placement) : null;
      if (captureFields && !capture) {
        active = false;
        callback({
                   status: "failed",
                   error: {
                     code: "settings-field-capture"
                   }
                 });
        return;
      }
      main.openOverlay({
                         mode: mode,
                         base: scope,
                         ownerPath: selected.path,
                         ownerGeneration: ownerGeneration,
                         entryPath: selected.entry,
                         identityPath: [
                           {
                             key: "id"
                           }
                         ],
                         identityValue: "plugin:" + base.pluginId,
                         overrideKey: "instanceSettings",
                         mergePolicy: "recursive_objects_replace_lists",
                         differencePolicy: "top_level_omit_equal"
                       }, function (result) {
                         if (!active) {
                           if (result.editor)
                             result.editor.detach();
                           return;
                         }
                         active = false;
                         if (result.status === "opened" && captureFields) {
                           if (!capture.current()) {
                             result.editor.detach();
                             callback({
                                        status: "failed",
                                        error: {
                                          code: "settings-field-capture"
                                        }
                                      });
                             return;
                           }
                           result.fieldCapture = capture;
                         }
                         callback(result);
                       });
    }
    main.completed.connect(attempt);
    main.statusChanged.connect(attempt);
    Service.pluginLifecycleChanged.connect(lifecycleChanged);
    if (scope) {
      scope.completed.connect(attempt);
      scope.statusChanged.connect(attempt);
    }
    Qt.callLater(attempt);
    return function () {
      if (active) {
        active = false;
        if (!submitted)
          disconnect();
      }
    };
  }
  function openRuntime(base, placement, callback) {
    return _open(base, Lists.copy(placement), "live", callback);
  }
  function openPreviewView(base, placement, scope, callback) {
    return _open(base, Lists.copy(placement), "view", callback, scope);
  }
  function readBarSettingsSnapshot(base, spot, mounted, project, callback) {
    const placement = {
      kind: "bar",
      list: barList(spot.output),
      section: spot.section,
      index: spot.index
    };
    const selected = address(placement);
    if (!selected || entryFor(placement)?.id !== "plugin:" + base.pluginId) {
      Qt.callLater(callback, "stale", null);
      return;
    }
    const main = Settings.store;
    const generation = main.info(selected.path).publicationGeneration;
    function placementCurrent() {
      return mounted() && barList(spot.output) === placement.list && JSON.stringify(address(placement)) === JSON.stringify(selected) && main.info(selected.path).publicationGeneration === generation && entryFor(placement)?.id === "plugin:" + base.pluginId;
    }
    _open(base, placement, "view", function (result) {
      const view = result.editor;
      let status = "unavailable";
      let settings = null;
      try {
        if (!placementCurrent() || result.error?.code === "overlay-identity" || (view && !view.placementToken))
          status = "stale";
        else if (result.status === "opened" && view?.ready) {
          settings = project(view.values);
          if (settings !== null)
            status = "ok";
        }
      } finally {
        view?.detach();
      }
      callback(status, settings);
    }, null, false, {
      address: selected,
      generation
    });
  }
  function createSettingsEditor(pluginKey, placement, base, fieldIntent) {
    if (!base || !base.settingsOwner || base.settingsOwner.closed || !placement || Service.getPluginAPI(pluginKey) !== base)
      return null;
    var editor = editorFactory.createObject(root, {
                                              fields: base.settingsOwner.store.settingsKeys
                                            });
    Service.retainPluginEditor(editor, base);
    var lifetime = editor._lifetime;
    editor.cancelOpen = _open(base, Lists.copy(placement), "editor", function (result) {
      if (!lifetime.alive || editor.closed) {
        if (result.editor)
          result.editor.detach();
        return;
      }
      if (result.status === "opened") {
        editor.fieldCapture = result.fieldCapture || null;
        editor.attach(result.editor);
      } else
        editor.openError = result.error?.code || "overlay-open";
    }, null, fieldIntent === true);
    return editor;
  }
}
