import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.ControlCenter
import qs.Scripts.dev.fixtures as LifecycleFixtures
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root
  readonly property string pluginKey: "values-fixture"
  readonly property var placement: ({
                                      kind: "bar",
                                      list: "global",
                                      section: "left",
                                      index: 0
                                    })
  readonly property var siblingPlacement: Object.assign({}, placement, {
                                                          index: 1
                                                        })
  readonly property var controlPlacement: ({
                                             kind: "controlCenter",
                                             section: "left",
                                             index: 0
                                           })
  property string phase: "start"
  property var first: null
  property var sibling: null
  property var base: null
  property var oldContext: null
  property var siblingContext: null
  property var removalReceipt: null
  property bool removalObservedPending: false
  property var readded: null
  property var moved: null
  property var controlApi: null
  property var controlView: null
  property var failedReceipt: null
  property var unloadReceipt: null
  property string directoryMode: ""
  property bool probeActive: false
  property var savedOwner: null
  property var unrenderedFailed: null
  property int probeChanges: 0
  property bool exercisePolicy: false
  readonly property var retryPlacement: ({
                                           kind: "controlCenter",
                                           section: "right",
                                           index: 0
                                         })
  readonly property var probeApi: probeActive ? PluginInstances.apiFor(pluginKey, retryPlacement) : null
  onProbeApiChanged: {
    if (probeApi && ++probeChanges > 2)
      fail("PLACEMENT_LIFETIME_ASSERT: failed open churns without a native publication");
  }

  SettingsWidgetPolicies {
    id: policies
    store: Settings.store
    settingsLoaded: root.exercisePolicy
    pluginRegistry: Registry
    pluginService: QtObject {
      readonly property bool initialized: true
      readonly property bool pluginsFullyLoaded: true
      signal placementPolicyInputsChanged
      signal pluginUnloaded(string key)
    }
  }

  Binding {
    target: PluginInstances
    property: "widgetPolicies"
    value: policies
    when: "widgetPolicies" in PluginInstances
  }

  Component {
    id: controlFactory
    ControlCenterWidgetLoader {
      widgetId: "plugin:" + root.pluginKey
      widgetScreen: Quickshell.screens[0]
      listSection: "left"
      widgetProps: ({
                      section: "left",
                      sectionWidgetIndex: 0
                    })
    }
  }
  Process {
    id: chmod
    command: ["chmod", root.directoryMode, Settings.configDir + "settings"]
    onExited: code => {
      try {
        root.check(code === 0, "private settings directory mode changes");
        root.phase = root.directoryMode === "0500" ? "blocked" : "writable";
      } catch (error) {
        root.fail(error);
      }
    }
  }

  FileView {
    id: manifestFile
    path: Settings.configDir + "plugins/values-fixture/1.0.0/manifest.json"
    blockLoading: true
  }

  function check(ok, message) {
    if (!ok)
      throw new Error("PLACEMENT_LIFETIME_ASSERT: " + message);
  }

  function fail(error) {
    console.error(String(error));
    Qt.exit(2);
  }

  function submit(place, command, nextPhase) {
    const selected = PluginInstances.address(place);
    const editor = Settings.createRecordListEditor(selected.path, selected.entry.slice(0, -1));
    check(!!editor, "native placement list commands");
    phase = "admitting";
    check(editor.submit([command], result => {
      try {
        editor.detach();
        root.check(result.status === "admitted" && result.refreshState === "current", "native list edit settles");
        root.phase = nextPhase;
      } catch (error) {
        root.fail(error);
      }
    }), "submit native list edit");
  }

  function drive() {
    if (phase === "start" && Settings.isLoaded) {
      phase = "owner";
      manifestFile.waitForJob();
      const manifest = JSON.parse(manifestFile.text());
      Registry.installedPlugins = {
        "values-fixture": manifest
      };
      Service._openSettingsOwner(pluginKey, function (owner) {
        try {
          root.check(!!owner, "native owner appears");
          root.base = Service.createPluginAPI(root.pluginKey, manifest, owner, {}, {}, {});
          const component = Qt.createComponent(Qt.resolvedUrl("Scripts/dev/fixtures/plugin-placement-widget.qml"));
          LifecycleFixtures.PluginLifecycleFixture.replace({
                                                             "values-fixture": {
                                                               api: root.base,
                                                               manifest: manifest,
                                                               controlCenterWidget: component,
                                                               serving: true
                                                             }
                                                           });
          root.check(component.status === Component.Ready && ControlCenterWidgetRegistry.registerPluginWidget(root.pluginKey, component, {}), "register real control-center loader fixture");
          // The native owner queues this first, while the facade still has the
          // previous generation. The effective bar rows remain identical.
          root.exercisePolicy = true;
          root.first = PluginInstances.apiFor(root.pluginKey, root.placement);
          root.sibling = PluginInstances.apiFor(root.pluginKey, root.siblingPlacement);
          root.phase = "policy";
        } catch (error) {
          root.fail(error);
        }
      });
    } else if (phase === "policy") {
      check(!first?.settingsError && !sibling?.settingsError, "policy generation must settle before acquiring overlays");
      first = first || PluginInstances.apiFor(pluginKey, placement);
      sibling = sibling || PluginInstances.apiFor(pluginKey, siblingPlacement);
      if (first?.settingsReady && sibling?.settingsReady)
        phase = "ready";
    } else if (phase === "ready" && first?.settingsReady && sibling?.settingsReady) {
      check(first !== sibling && first.settingsView.label === "global" && sibling.settingsView.label === "sibling-global", "duplicate plugin IDs have distinct placement handles");
      oldContext = first.settingsContext;
      siblingContext = sibling.settingsContext;
      sibling._placementReplacedChanged.connect(function () {
        root.removalObservedPending = root.sibling._pendingSettingsSaves > 0;
      });
      submit(siblingPlacement, {
               op: "remove",
               index: 1
             }, "removed");
      check(sibling.saveSettings(result => {
        try {
          root.check(root.sibling !== null, "detached placement is alive while its native receipt is delivered");
          root.removalReceipt = result;
        } catch (error) {
          root.fail(error);
        }
      }), "request native selected save behind queued list edit");
    } else if (phase === "removed") {
      phase = "retiring";
      retirement.start();
    } else if (phase === "inserted") {
      readded = PluginInstances.apiFor(pluginKey, siblingPlacement);
      phase = "opening-readded";
    } else if (phase === "opening-readded" && readded?.settingsReady) {
      check(readded.settingsContext !== siblingContext && readded.settingsView.label === "readded", "same address has a new context and reads re-added values");
      siblingContext = readded.settingsContext;
      submit(siblingPlacement, {
               op: "move",
               index: 1,
               to: 0
             }, "moved");
    } else if (phase === "moved" && first === null && readded === null) {
      check(!oldContext.current() && !siblingContext.current(), "move retires both observable old mappings");
      moved = PluginInstances.apiFor(pluginKey, placement);
      phase = "opening-moved";
    } else if (phase === "opening-moved" && moved?.settingsReady) {
      check(moved.settingsView.label === "readded" && moved.settingsContext !== siblingContext, "moved row has a newly acquired API at its destination");
      controlView = controlFactory.createObject(root);
      phase = "control-view";
    } else if (phase === "control-view") {
      controlApi = PluginInstances.latestInvocationApi(base);
      if (!controlApi?.settingsReady)
        return;
      check(controlApi.placement.kind === "controlCenter" && controlApi.settingsView.label === "control-left", "real loader registers its placed API as invocation recipient");
      controlView.destroy();
      phase = "control-undrawn";
    } else if (phase === "control-undrawn" && controlView === null) {
      check(controlApi.settingsContext.current() && PluginInstances.latestInvocationApi(base) === controlApi, "undrawing control center keeps placement and invocation");
      moved.pluginSettings.label = "attempted";
      directoryMode = "0500";
      phase = "chmod";
      chmod.running = true;
    } else if (phase === "blocked" && moved.pluginSettings.label === "attempted") {
      phase = "saving";
      check(moved.saveSettings(result => {
        root.failedReceipt = result;
      }) && moved._pendingSettingsSaves === 1, "real placed save admits pending request");
      // Left is a different native settings leaf: removing the live control
      // placement must not turn it into the failed bar API's recipient.
      submit(controlPlacement, {
               op: "remove",
               index: 0
             }, "control-removed");
    } else if (phase === "control-removed" && failedReceipt && controlApi === null) {
      check(failedReceipt.status === "failed", "requested native write fails on the read-only settings directory");
      check(PluginInstances.latestInvocationApi(base) === null, "real control removal retires undrawn invocation");
      submit(placement, {
               op: "remove",
               index: 0
             }, "failed-placement-removed");
    } else if (phase === "failed-placement-removed" && moved && !moved.settingsContext.current()) {
      check(!moved.settingsReady && moved.settingsError === "overlay-identity", "failed API is fenced, not dropped or retargeted");
      phase = "settling";
      PluginInstances.settlePlugin(pluginKey, result => {
        root.unloadReceipt = result;
      }, false);
    } else if (phase === "settling" && unloadReceipt) {
      check(unloadReceipt === failedReceipt && moved !== null, "plugin retirement sees the same failed receipt and retains its owner");
      directoryMode = "0700";
      phase = "chmod";
      chmod.running = true;
    } else if (phase === "writable") {
      phase = "recovering";
      Settings.store.saveSelected([PluginInstances.address(placement).path], result => {
        try {
          root.check(result.status === "saved", "native covering save recovers the failed work");
          root.phase = "recovered";
        } catch (error) {
          root.fail(error);
        }
      });
    } else if (phase === "recovered" && moved === null) {
      check(PluginInstances.entryFor(placement).instanceSettings.label === "global", "recovery did not leak the retired value into the shifted sibling");
      savedOwner = base.settingsOwner;
      base.settingsOwner = null;
      probeActive = true;
      phase = "open-refusal";
    } else if (phase === "open-refusal" && probeApi?.settingsError === "overlay-owner") {
      submit(placement, {
               op: "set",
               index: 0,
               field: "tag",
               value: "unrelated-publication"
             }, "unrelated-publication");
    } else if (phase === "unrelated-publication") {
      phase = "waiting-for-churn";
      retryBoundary.start();
    } else if (phase === "retry-publication" && probeApi?.settingsReady) {
      check(probeChanges === 2 && probeApi.settingsView.label === "control-right", "new native publication permits exactly one live retry");
      base.settingsOwner = null;
      unrenderedFailed = PluginInstances.apiFor(pluginKey, controlPlacement);
      phase = "unrendered-failure";
    } else if (phase === "unrendered-failure" && unrenderedFailed?.settingsError === "overlay-owner") {
      base.settingsOwner = savedOwner;
      submit(controlPlacement, {
               op: "remove",
               index: 0
             }, "unrendered-removed");
    } else if (phase === "unrendered-removed") {
      phase = "wait-for-unrendered-retirement";
      failedRetirement.start();
    }
  }

  Timer {
    id: failedRetirement
    interval: 400
    onTriggered: {
      try {
        root.check(root.unrenderedFailed === null, "removed failed-open API is reclaimed without another lookup");
        console.log("PLACEMENT_LIFETIME: PASS");
        Qt.exit(0);
      } catch (error) {
        root.fail(error);
      }
    }
  }

  Timer {
    interval: 30
    repeat: true
    running: true
    onTriggered: {
      try {
        root.drive();
      } catch (error) {
        root.fail(error);
      }
    }
  }
  Timer {
    id: retryBoundary
    interval: 200
    onTriggered: {
      try {
        root.check(root.probeChanges === 1 && root.probeApi.settingsError === "overlay-owner", "failed open is cached until inputs change");
        root.base.settingsOwner = root.savedOwner;
        root.submit(root.retryPlacement, {
                      op: "set",
                      index: 0,
                      field: "tag",
                      value: "retry-publication"
                    }, "retry-publication");
      } catch (error) {
        root.fail(error);
      }
    }
  }
  Timer {
    id: retirement
    interval: 1200
    onTriggered: {
      try {
        root.check(root.first?.settingsReady && root.oldContext.current(), "unchanged sibling retains its original API");
        root.check(!root.siblingContext.current(), "removed native placement invalidates its captured context");
        root.check(root.removalObservedPending && root.removalReceipt?.status !== "failed" && !!root.removalReceipt, "native token retires before requested save settles");
        root.check(root.sibling === null, "removed placement API is reclaimed without an address lookup");
        root.submit(root.siblingPlacement, {
                      op: "insert",
                      index: 1,
                      value: {
                        id: "plugin:values-fixture",
                        instanceSettings: {
                          label: "readded"
                        }
                      }
                    }, "inserted");
      } catch (error) {
        root.fail(error);
      }
    }
  }
}
