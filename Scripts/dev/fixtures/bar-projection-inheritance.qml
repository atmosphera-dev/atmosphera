pragma ComponentBehavior: Bound

// The driver supplies private disk shards.
import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Bar as Rendered
import qs.Modules.Panels.Settings.Bar as Editors
import qs.Services.Plugins as Plugins
import qs.Services.UI

Item {
  id: root
  readonly property string mode: Quickshell.env("BAR_PROJECTION_MODE")
  readonly property string action: Quickshell.env("BAR_PROJECTION_CASE")
  readonly property bool cold: mode === "restart"
  readonly property var testScreen: Quickshell.screens[0] || null
  property bool begun: false
  property var waiting: null
  property var next: null
  property var globalBefore: null
  property var overrideBefore: null
  property bool insertPending: false
  property int revisionBefore: 0
  property int admissions: 0
  readonly property var monitor: monitorLoader.item
  readonly property var bar: barLoader.item

  QtObject {
    id: plugins
    property bool initialized: true
    property bool pluginsFullyLoaded: true
    signal placementPolicyInputsChanged
    signal pluginUnloaded
  }
  QtObject {
    id: registry
    property var installedPlugins: ({})
    function isPluginEnabled(id) {
      return false;
    }
  }
  Plugins.SettingsWidgetPolicies {
    id: publisher
    store: Settings.store
    settingsLoaded: Settings.isLoaded && root.mode !== "discover" && root.mode !== "batches"
    pluginService: plugins
    pluginRegistry: registry
  }
  QtObject {
    id: controlledStore
    property var calls: []
    function updateRecordListPolicy(id, metadata, callback) {
      calls.push({
                   id: id,
                   metadata: metadata,
                   callback: callback
                 });
      return "fixture-" + calls.length;
    }
  }
  Plugins.SettingsWidgetPolicies {
    id: controlledPublisher
    store: controlledStore
    settingsLoaded: false
    pluginService: plugins
    pluginRegistry: registry
  }
  Loader {
    id: monitorLoader
    active: Settings.isLoaded && root.testScreen !== null && root.mode !== "discover" && root.mode !== "batches"
    sourceComponent: Editors.MonitorWidgetsConfig {
      screen: root.testScreen
    }
    onLoaded: root.usePublisher(item)
  }
  Loader {
    id: barLoader
    active: Settings.isLoaded && root.testScreen !== null && root.mode !== "discover" && root.mode !== "batches"
    sourceComponent: Rendered.Bar {
      screen: root.testScreen
      width: root.testScreen.width
      height: 40
    }
  }

  function usePublisher(editor) {
    // Let the same fixture exercise the pre-fix editor on the parent.
    if ("widgetPolicies" in editor)
      editor.widgetPolicies = publisher;
  }

  function check(ok, message) {
    if (!ok)
      throw new Error("BAR_PROJECTION_ASSERT: " + message);
  }
  function fail(error) {
    console.error(String(error));
    Qt.exit(2);
  }
  function waitFor(predicate, continuation) {
    check(waiting === null, "one fixture continuation");
    waiting = predicate;
    next = continuation;
  }
  function selected() {
    return Settings.getBarWidgetsForScreen(testScreen.name);
  }
  function globals() {
    return JSON.stringify([Settings.data.bar.widgets.left, Settings.data.bar.widgets.center, Settings.data.bar.widgets.right]);
  }
  function ids(rows) {
    return rows.map(function (row) {
      return row.id;
    });
  }
  function modelIds(model) {
    var result = [];
    for (let i = 0; i < model.count; ++i)
      result.push(model.get(i).id);
    return result;
  }
  function expectedIds(finalState) {
    var result = {
      left: ["Volume", "Spacer"],
      center: [],
      right: ["Volume"]
    };
    if (!finalState)
      return result;
    if (action === "remove")
      result.left = ["Volume"];
    else if (action === "reorder")
      result.left = ["Spacer", "Volume"];
    else if (action === "move") {
      result.left = ["Volume"];
      result.center = ["Spacer"];
    } else if (action === "insert")
      result.right = ["Volume", "Spacer"];
    return result;
  }
  function consumersMatch(finalState) {
    if (!bar)
      return false;
    var expected = expectedIds(finalState);
    var widgets = selected();
    return ["left", "center", "right"].every(function (section) {
      return JSON.stringify(ids(widgets[section])) === JSON.stringify(expected[section]) && JSON.stringify(modelIds(bar[section + "WidgetsModel"])) === JSON.stringify(expected[section]);
    });
  }
  function assertConsumers(finalState) {
    check(consumersMatch(finalState), "actual Bar section models and selected Settings rows");
    var widgets = selected();
    var volume = widgets.left.find(function (row) {
      return row.id === "Volume";
    });
    var edited = finalState && (action === "field" || action === "existing" || action === "duplicate");
    check(volume.middleClickCommand === (edited ? "fixture-command" : BarWidgetRegistry.widgetMetadata.Volume.middleClickCommand), "selected built-in field value");
    check(volume.displayMode === BarWidgetRegistry.widgetMetadata.Volume.displayMode, "id-only Volume receives display default");
    check(widgets.right[0].instanceSettings.keep === true, "preserved instanceSettings visible");
    check(widgets.right[0].opaque === undefined && widgets.right[0].wide === undefined, "normalization hides raw-only members");
    if (globalBefore !== null)
      check(globals() === globalBefore, "global source unchanged by monitor edit");
    if (action === "duplicate") {
      const rows = Settings.data.bar.screenOverrides;
      check(rows.length === 2 && rows[1].opaque === "later-duplicate", "later same-name record retained");
      check(rows[1].widgets.left[0].middleClickCommand === "duplicate-command", "first-match edit leaves later duplicate unchanged");
    }
  }
  function finish(marker) {
    console.log("BAR_PROJECTION: " + marker + " " + action);
    Qt.exit(0);
  }
  function saveAndObserve() {
    Settings.saveSelected([["bar", "screenOverrides"]], function (result) {
      try {
        check(result.status === "saved" || result.status === "nothing_to_save", "acknowledged selected persistence");
        waitFor(function () {
          return consumersMatch(true);
        }, function () {
          assertConsumers(true);
          check(admissions === 1, "one current native admission");
          finish("SAVED_PASS");
        });
      } catch (error) {
        fail(error);
      }
    });
  }
  function admitted(result) {
    // refreshState is added by SettingsListCommands, not by the native signal.
    check(result.status === "admitted", "native command admission");
    admissions++;
  }
  function edit() {
    assertConsumers(false);
    globalBefore = globals();
    overrideBefore = JSON.stringify(Settings.data.bar.screenOverrides);
    if (action === "stale") {
      stalePublication();
      return;
    }
    if (action === "disabled") {
      refusedDisabled();
      return;
    }
    if (action === "insert") {
      revisionBefore = BarService.widgetsRevision;
      insertPending = true;
      check(monitor._addWidgetToSection("Spacer", "right"), "actual add path queued; unrelated sparse left copied");
      return;
    }
    if (action === "field" || action === "existing" || action === "duplicate") {
      const fields = monitor.captureWidgetSettings("left", 0);
      check(fields !== null, "built-in field capture under ready six-policy batch");
      check(fields.submit({
                            middleClickCommand: "fixture-command"
                          }, function (result) {
                            try {
                              check(result.status === "saved" || result.status === "nothing_to_save", "field editor selected save receipt");
                              fields.detach();
                              saveAndObserve();
                            } catch (error) {
                              fail(error);
                            }
                          }), "built-in field command queued");
      return;
    }
    var interaction = monitor.captureWidgetInteraction("left", 1);
    check(interaction !== null, "membership capture under ready six-policy batch");
    check(interaction.submit(action, action === "move" ? "center" : action === "reorder" ? 0 : null, function (result) {
      try {
        check(result.status === "admitted" && result.refreshState === "current", "membership receipt");
        interaction.detach();
        saveAndObserve();
      } catch (error) {
        fail(error);
      }
    }), "first inherited membership command queued");
  }
  function refusedDisabled() {
    var interaction = monitor.captureWidgetInteraction("left", 1);
    check(interaction !== null, "disabled stored override follows inherited display");
    check(interaction.submit("remove", null, function (result) {
      try {
        check(result.status === "failed" && result.error.code === "list-edit-operation", "existing raw copy destination refuses");
        interaction.detach();
        assertRefusal();
      } catch (error) {
        fail(error);
      }
    }), "disabled destination refusal belongs to native validation");
  }
  function stalePublication() {
    var interaction = monitor.captureWidgetInteraction("left", 1);
    check(interaction !== null, "retained pre-publication capture");
    var token = publisher.captureBatch("bar");
    publisher.update();
    check(publisher.captureBatch("bar") === null && !publisher.ownsBatch("bar", token), "publication immediately invalidates token");
    check(monitor.captureWidgetInteraction("left", 0) === null, "capture refused during publication");
    var returned = false;
    check(!interaction.submit("remove", null, function (result) {
      try {
        check(returned, "stale refusal callback is asynchronous");
        check(result.status === "failed" && result.error.code === "list-edit-conflict", "stale captured command refuses");
        interaction.detach();
        waitFor(function () {
          return publisher.isCurrent("bar") && consumersMatch(false);
        }, assertRefusal);
      } catch (error) {
        fail(error);
      }
    }), "stale submission not queued or replayed");
    returned = true;
  }
  function assertRefusal() {
    check(JSON.stringify(Settings.data.bar.screenOverrides) === overrideBefore, "refusal leaves destination unchanged");
    check(admissions === 0, "refusal admits no edit");
    assertConsumers(false);
    finish("REFUSED_PASS");
  }

  // Same production publisher, controlled receipts: this complements, rather
  // than substitutes for, the native-store/copy/consumer/save cases above.
  function barCalls() {
    var calls = controlledStore.calls.filter(function (call) {
      return call.id.indexOf("bar-") === 0 || call.id.indexOf("screen-") === 0;
    });
    check(JSON.stringify(calls.map(function (call) {
      return call.id;
    })) === JSON.stringify(["bar-left", "bar-center", "bar-right", "screen-left", "screen-center", "screen-right"]), "exact six-member metadata batch");
    check(calls.every(function (call) {
      return JSON.stringify(call.metadata) === JSON.stringify(calls[0].metadata);
    }), "all six metadata calls receive equal facts");
    check(calls[0].metadata.entries.some(function (entry) {
      return entry.key === "Volume" && entry.normalize && entry.defaults.displayMode !== undefined;
    }), "real registry metadata used");
    return calls;
  }
  function settle(calls, failedIndex) {
    calls.forEach(function (call, index) {
      call.callback({
                      status: index === failedIndex ? "failed" : "projected"
                    });
    });
  }
  function republishControlled() {
    controlledStore.calls = [];
    controlledPublisher.update();
    check(controlledPublisher.captureBatch("bar") === null, "no token during pending batch");
    return barCalls();
  }
  function batchCases() {
    controlledPublisher.settingsLoaded = true;
    var first = barCalls();
    first.slice(0, 5).forEach(function (call) {
      call.callback({
                      status: "projected"
                    });
    });
    check(controlledPublisher.captureBatch("bar") === null, "five receipts cannot open six-policy batch");
    first[5].callback({
                        status: "projected"
                      });
    var token = controlledPublisher.captureBatch("bar");
    check(token !== null && controlledPublisher.ownsBatch("bar", token), "six successful receipts open batch");
    var failed = republishControlled();
    check(!controlledPublisher.ownsBatch("bar", token), "equal publication revokes old token");
    settle(failed, 3);
    check(!controlledPublisher.isCurrent("bar") && controlledPublisher.captureBatch("bar") === null, "partial failed batch stays unavailable");
    var old = republishControlled();
    var latest = republishControlled();
    settle(old, -1);
    check(controlledPublisher.captureBatch("bar") === null, "late old success cannot settle replacement");
    settle(latest, -1);
    var current = controlledPublisher.captureBatch("bar");
    settle(old, 0);
    check(current !== token && controlledPublisher.ownsBatch("bar", current), "late old failure cannot revoke ready replacement");
    finish("BATCH_PASS");
  }
  function begin() {
    if (begun || !testScreen)
      return;
    begun = true;
    if (mode === "discover") {
      console.log("BAR_PROJECTION_SCREEN: " + JSON.stringify(testScreen.name));
      Qt.exit(0);
    } else if (mode === "batches") {
      batchCases();
    } else {
      const edited = cold && action !== "disabled" && action !== "stale";
      waitFor(function () {
        return publisher.isCurrent("bar") && monitor && consumersMatch(edited);
      }, function () {
        if (cold) {
          assertConsumers(edited);
          finish("RESTART_PASS");
        } else {
          edit();
        }
      });
    }
  }
  Connections {
    target: Settings.store
    function onCompleted(result) {
      if (result.operation !== "editRecordList" || root.cold)
        return;
      try {
        if (result.status === "admitted")
          root.admitted(result);
        if (root.insertPending) {
          root.insertPending = false;
          root.check(result.status === "admitted", "actual add admission");
          // The actual add callback advances this revision only for a current
          // adapter receipt. Wait for that consumer-visible admission signal.
          root.waitFor(function () {
            return BarService.widgetsRevision > root.revisionBefore;
          }, root.saveAndObserve);
        }
      } catch (error) {
        root.fail(error);
      }
    }
  }
  Timer {
    interval: 20
    running: true
    repeat: true
    onTriggered: {
      try {
        root.begin();
        if (root.waiting && root.waiting()) {
          const continuation = root.next;
          root.waiting = null;
          root.next = null;
          continuation();
        }
      } catch (error) {
        root.fail(error);
      }
    }
  }
  Timer {
    interval: 45000
    running: true
    onTriggered: root.fail("fixture watchdog waiting for " + root.mode + "/" + root.action)
  }
}
