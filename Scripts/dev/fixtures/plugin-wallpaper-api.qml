import QtQuick
import Quickshell
import Quickshell.Io
import "wallpaper-api-events.js" as Events
import qs.Commons
import qs.Scripts.dev.fixtures as LifecycleFixtures
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root

  readonly property string outputName: Quickshell.screens[0]?.name ?? ""
  readonly property string picture: Quickshell.env("MW_WALLPAPER_TEST_PICTURE")
  readonly property bool linked: Quickshell.env("MW_WALLPAPER_TEST_LINKED") === "1"
  readonly property bool restarting: Quickshell.env("MW_WALLPAPER_TEST_RESTART") === "1"
  property var results: ({})
  property var changes: []
  property var events: []
  property var nativeApi: null
  property bool initializing: false
  property bool started: false
  property string phase: "refusing"
  property int workspaceChanges: 0
  property var expectedOnDisk: null
  property bool failed: false
  readonly property var phaseSettlements: ({
                                             refusing: {
                                               missing: "refused",
                                               refusing: "refused"
                                             },
                                             native: {
                                               empty: "empty-source",
                                               superseded: "superseded",
                                               accepted: "",
                                               dark: ""
                                             },
                                             output: {
                                               restoreLight: "",
                                               restoreDark: "",
                                               clearLight: "",
                                               invalidTarget: "invalid-target"
                                             },
                                             workspace: {
                                               hiddenOutput: "",
                                               activeWorkspace: ""
                                             },
                                             linked: {
                                               restoreLinked: ""
                                             }
                                           })

  PluginInstanceApi {
    id: instanceApi
    base: root.nativeApi
  }

  Connections {
    target: root.nativeApi?.wallpaper ?? null
    function onChanged(screenName, path) {
      root.changes.push([screenName, path]);
      root.events.push(["changed", screenName, path]);
    }
  }

  function require(condition, message) {
    if (!condition)
      throw new Error(message + ": " + JSON.stringify({
                                                        results: root.results,
                                                        events: root.events
                                                      }));
  }

  function receive(name) {
    return result => root.recordSettlement(name, result);
  }

  function recordSettlement(name, result) {
    root.events.push(["settled", name]);
    if (!root.results[name])
      root.results[name] = [];
    root.results[name].push(result);
    if (root.results[name].length !== 1) {
      fail("duplicate settlement for " + name + ": " + JSON.stringify(root.events));
      return;
    }
    // Leave the current request/callback stack before making new requests.
    Qt.callLater(root.advance);
  }

  function fail(error) {
    failed = true;
    console.warn("MW_WALLPAPER_API: FAIL " + error);
    Qt.exit(1);
  }

  function checkCurrentDoesNotInheritIntoState() {
    const before = JSON.stringify(instanceApi.wallpaper.snapshot());
    const notifications = changes.length;
    const path = instanceApi.wallpaper.current("mw-missing-output");
    require(path === "solid://#010101", "current must resolve the active output fallback");
    require(JSON.stringify(instanceApi.wallpaper.snapshot()) === before, "current added an inherited output to the wallpaper state");
    require(changes.length === notifications, "current emitted wallpaper changed for a read");
  }

  function checkWallpaperEventLifetime() {
    const id = "mw-wallpaper-event-lifetime";
    const old = Service.createPluginAPI(id, {}, null, {}, {}, {}, "en", Quickshell.shellDir);
    LifecycleFixtures.PluginLifecycleFixture.publish(id, {
                                                       api: old,
                                                       manifest: {}
                                                     });
    const oldEvents = [];
    const collectOld = (screen, path) => oldEvents.push([screen, path]);
    old.wallpaper.changed.connect(collectOld);
    const first = "solid://#212121";
    const next = "solid://#232323";
    // Isolate event forwarding from cache mutations and decode settlement.
    WallpaperService.wallpaperChanged(outputName, first);
    require(oldEvents.length === 1 && oldEvents[0][0] === outputName && oldEvents[0][1] === first, "loaded plugin must receive the wallpaper event");
    Service.unloadPlugin(id, true);
    require(!Service.loadedPlugins[id], "event fixture plugin did not unload");
    const replacement = Service.createPluginAPI(id, {}, null, {}, {}, {}, "en", Quickshell.shellDir);
    LifecycleFixtures.PluginLifecycleFixture.publish(id, {
                                                       api: replacement,
                                                       manifest: {}
                                                     });
    const newEvents = [];
    const collectNew = (screen, path) => newEvents.push([screen, path]);
    replacement.wallpaper.changed.connect(collectNew);
    WallpaperService.wallpaperChanged(outputName, next);
    require(oldEvents.length === 1, "retired plugin received wallpaper event after unload");
    require(newEvents.length === 1 && newEvents[0][0] === outputName && newEvents[0][1] === next, "replacement plugin must receive exactly one wallpaper event");
    old.wallpaper.changed.disconnect(collectOld);
    replacement.wallpaper.changed.disconnect(collectNew);
    Service.unloadPlugin(id, true);
  }

  function start() {
    require(outputName && picture, "real output and image fixture required");
    if (!restarting) {
      Settings.data.colorSchemes.darkMode = false;
      checkWallpaperEventLifetime();
    }
    nativeApi = Service.createPluginAPI("mw-wallpaper-fixture", {}, null, {}, {}, {}, "en", Quickshell.shellDir);
    if (!nativeApi?.wallpaper) {
      console.warn("MW_WALLPAPER_API: RED native wallpaper facade missing");
      Qt.exit(2);
      return;
    }
    require(instanceApi.wallpaper === nativeApi.wallpaper, "placed plugin does not forward the native facade");
    require(Settings.data.wallpaper.linkLightAndDarkWallpapers === linked, "fixture link setting did not load");
    if (restarting) {
      const paths = instanceApi.wallpaper.snapshot()[outputName];
      const light = linked ? "solid://#717171" : "solid://#949494";
      const dark = linked ? light : "solid://#828282";
      require(paths?.light === light && paths?.dark === dark, "restored slots did not survive restart: " + JSON.stringify(paths));
      pass();
      return;
    }
    WallpaperService.currentWallpapers = ({
                                            [outputName]: "solid://#010101",
                                            "mw-unconnected": {
                                              light: "/only-light",
                                              dark: ""
                                            }
                                          });
    const initial = instanceApi.wallpaper.snapshot();
    require(initial[outputName].light === "solid://#010101" && initial[outputName].dark === "solid://#010101", "linked path must normalize");
    require(initial["mw-unconnected"].light === "/only-light" && initial["mw-unconnected"].dark === "", "snapshot must preserve empty slots");
    initial[outputName].light = "mutated";
    require(instanceApi.wallpaper.current(outputName) === "solid://#010101", "snapshot must be detached");
    checkCurrentDoesNotInheritIntoState();

    if (linked) {
      phase = "linked";
      WallpaperService.currentWallpapers = ({
                                              [outputName]: "solid://#717171"
                                            });
      const captured = instanceApi.wallpaper.snapshot()[outputName];
      require(captured.light === "solid://#717171" && captured.dark === captured.light, "linked capture is not a single wallpaper");
      WallpaperService.currentWallpapers = ({
                                              [outputName]: "solid://#010101"
                                            });
      restoreOutput(captured.dark, outputName, "dark", "restoreLinked");
      return;
    }

    const component = Qt.createComponent(Quickshell.shellDir + "/Services/Plugins/PluginWallpaperApi.qml");
    require(component.status === Component.Ready, component.errorString());
    const missing = component.createObject(root);
    const refusing = component.createObject(root, {
                                              requestRoute: () => false
                                            });
    missing.request("solid://#222222", {
                      screen: outputName
                    }, receive("missing"));
    refusing.request("solid://#333333", {
                       screen: outputName
                     }, receive("refusing"));
  }

  function startNativeRequests() {
    require(root.changes.length === 0 && instanceApi.wallpaper.current(outputName) === "solid://#010101", "non-native requests changed wallpaper");
    instanceApi.wallpaper.request("", {}, receive("empty"));
    instanceApi.wallpaper.request("solid://#404040", {
                                    screen: outputName,
                                    slot: "light"
                                  }, receive("superseded"));
    instanceApi.wallpaper.request(picture, {
                                    screen: outputName,
                                    slot: "light"
                                  }, receive("accepted"));
    instanceApi.wallpaper.request("solid://#606060", {
                                    screen: outputName,
                                    slot: "dark"
                                  }, receive("dark"));
  }

  function restoreOutput(path, screen, slot, name) {
    instanceApi.wallpaper.request(path, {
                                    screen: screen,
                                    slot: slot,
                                    scope: "output"
                                  }, receive(name));
  }

  function startOutputRestore() {
    WallpaperService.currentWallpapers = ({
                                            [outputName]: {
                                              light: "solid://#717171",
                                              dark: "solid://#828282"
                                            },
                                            "mw-unconnected": {
                                              light: "",
                                              dark: ""
                                            }
                                          });
    const captured = instanceApi.wallpaper.snapshot();
    WallpaperService.currentWallpapers = ({
                                            [outputName]: "solid://#010101",
                                            "mw-unconnected": {
                                              light: "/only-light",
                                              dark: ""
                                            }
                                          });
    restoreOutput(captured[outputName].light, outputName, "light", "restoreLight");
    restoreOutput(captured[outputName].dark, outputName, "dark", "restoreDark");
    restoreOutput(captured["mw-unconnected"].light, "mw-unconnected", "light", "clearLight");
    restoreOutput("solid://#999999", undefined, "dark", "invalidTarget");
  }

  function startWorkspaceRequests() {
    Settings.data.wallpaper.workspaceMode = "perWorkspace";
    // Supply a deterministic active route; the compositor regression exercises
    // live route discovery and switching separately.
    WallpaperService._activeWorkspaceKeys = ({
                                               [outputName]: "mw-workspace"
                                             });
    WallpaperService._workspaceWallpapers = ({
                                               "mw-workspace": {
                                                 light: "solid://#939393",
                                                 dark: ""
                                               }
                                             });
    workspaceChanges = changes.length;
    restoreOutput("solid://#949494", outputName, "light", "hiddenOutput");
    instanceApi.wallpaper.request("solid://#959595", {
                                    screen: outputName,
                                    slot: "light"
                                  }, receive("activeWorkspace"));
  }

  function checkSettled(expected) {
    for (const key in expected) {
      require(Events.settlementMatches(results[key], expected[key]), "incorrect settlement for " + key);
    }
  }

  function checkNotification(name, path) {
    require(Events.notifiedBefore(events, name, outputName, path), "notification did not precede " + name + " settlement");
  }

  function advance() {
    if (failed || expectedOnDisk)
      return;
    const expected = phaseSettlements[phase];
    if (!Events.phaseReady(results, Object.keys(expected)))
      return;
    try {
      checkSettled(expected);
      checkPhase();
    } catch (error) {
      fail(error);
    }
  }

  function checkPhase() {
    if (phase === "refusing") {
      phase = "native";
      startNativeRequests();
      return;
    }

    const snapshot = instanceApi.wallpaper.snapshot();
    const paths = snapshot[outputName];
    const current = instanceApi.wallpaper.current(outputName);
    if (phase === "linked") {
      require(paths.light === "solid://#717171" && paths.dark === paths.light && current === paths.light, "linked restore did not write both slots");
      checkNotification("restoreLinked", current);
      waitForPersistence(snapshot);
      return;
    }
    if (phase === "native") {
      require(paths.light === picture && paths.dark === "solid://#606060", "snapshot does not reflect accepted slots");
      require(current === picture, "current does not report effective appearance");
      require(changes.length === 2 && changes.some(row => row[0] === outputName && row[1] === picture), "wallpaper signal not scoped to actual changes");
      checkNotification("accepted", picture);
      phase = "output";
      startOutputRestore();
      return;
    }
    require(paths.dark === "solid://#828282" && snapshot["mw-unconnected"].light === "" && snapshot["mw-unconnected"].dark === "", "exact output slots not restored");
    if (phase === "output") {
      require(paths.light === "solid://#717171" && current === paths.light, "unlinked restore lost a saved slot");
      checkNotification("restoreLight", current);
      phase = "workspace";
      startWorkspaceRequests();
      return;
    }
    require(paths.light === "solid://#949494" && current === "solid://#959595", "output restore and active workspace request did not stay independent");
    const workspaceEvents = changes.slice(workspaceChanges);
    require(workspaceEvents.length === 1 && workspaceEvents[0][0] === outputName && workspaceEvents[0][1] === current, "hidden output restore emitted a visible change");
    checkNotification("activeWorkspace", current);
    waitForPersistence(snapshot);
  }

  function waitForPersistence(snapshot) {
    expectedOnDisk = snapshot;
    Qt.callLater(root.checkPersistence);
  }

  function checkPersistence() {
    if (!failed && expectedOnDisk && cache.loaded && Events.persistedSlots(cache.text(), expectedOnDisk))
      pass();
  }

  function pass() {
    console.log("MW_WALLPAPER_API: PASS " + JSON.stringify({
                                                             linked: linked,
                                                             restarting: restarting,
                                                             results: results,
                                                             events: events
                                                           }));
    Qt.quit();
  }

  FileView {
    id: cache
    path: root.restarting ? "" : Settings.cacheDir + "wallpapers.json"
    printErrors: false
    watchChanges: true
    onFileChanged: reload()
    onLoaded: Qt.callLater(root.checkPersistence)
  }

  Timer {
    interval: 35
    running: !root.started
    repeat: true
    onTriggered: {
      if (!Settings.isLoaded)
        return;
      if (!root.initializing) {
        root.initializing = true;
        ImageCacheService.init();
        WallpaperService.init();
      }
      if (!WallpaperService.isInitialized || !ImageCacheService.initialized)
        return;
      root.started = true;
      try {
        root.start();
      } catch (error) {
        root.fail(error);
      }
    }
  }
}
