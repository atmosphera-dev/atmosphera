import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.DesktopWidgets as Desktop
import qs.Modules.DesktopWidgets.Widgets as DesktopWidgets
import qs.Modules.Panels.Settings.Tabs as Tabs
import qs.Scripts.dev.fixtures as LifecycleFixtures
import qs.Services.Plugins
import qs.Services.UI

// Drive the production tab, popup and measured-mount owner with a private shard.
PanelWindow {
  id: root
  implicitWidth: 960
  implicitHeight: 540
  readonly property string mode: Quickshell.env("ATMOSPHERA_PLACEMENT_PROBE")
  // The real tab picks the first output, not a particular connector name.
  readonly property ShellScreen output: mode === "editor" ? Quickshell.screens[0] ?? null : Quickshell.screens.find(screen => screen.name === "Virtual-1") ?? null
  readonly property ShellScreen otherOutput: Quickshell.screens.find(screen => screen.name === (output?.name === "Virtual-1" ? "Virtual-2" : "Virtual-1")) ?? null
  readonly property string owner: output?.name ?? ""
  readonly property string otherOwner: otherOutput?.name ?? ""
  property bool started: false
  property var condition: null
  property var next: null
  property string waitingFor: ""
  property int saveCount: 0
  FileView {
    id: desktopSettingsFile
    path: root.mode === "unmeasured" ? Settings.configDir + "settings/desktopWidgets.json" : ""
    blockLoading: true
  }
  Process {
    id: blockSave
    command: ["chmod", "0500", "--", Settings.configDir + "settings"]
    onExited: function (exitCode, exitStatus) {
      try {
        root.check(exitCode === 0, "failed to block writes to the private fixture settings directory");
        const row = root.rows(root.owner)[0];
        root.check(row?.id === "AppShortcut" && !row.screenPlacement, "expected a legacy shortcut");
        root.check(DesktopWidgetRegistry.migrateMountedPlacement(root.owner, root.owner, [
                                                                   {
                                                                     row: row,
                                                                     savedRect: Qt.rect(300, 300, 80, 80),
                                                                     placement: null
                                                                   }
                                                                 ], Qt.size(root.output.width, root.output.height)), "migration not admitted");
      } catch (error) {
        root.fail(error);
      }
    }
  }

  Loader {
    id: tab
    active: Settings.isLoaded && root.mode === "editor"
    visible: false
    sourceComponent: Tabs.DesktopWidgetsTab {}
  }
  Loader {
    id: desktop
    active: Settings.isLoaded && !root.mode.endsWith("restart") && root.mode !== "save-failure"
    sourceComponent: Desktop.DesktopWidgets {}
  }
  QtObject {
    id: popupHost
    readonly property Item dialogParent: root.contentItem
    function close() {
      return true;
    }
    function requestPresentation() {
      return 0;
    }
    function showDialog(dialog) {
      return true;
    }
  }
  Loader {
    id: resetWidget
    active: root.mode === "reset" && Settings.isLoaded
    sourceComponent: DesktopWidgets.DesktopAppShortcut {
      theme: DesktopWidgetRegistry.coreTheme
      screen: root.output
      desktopViewport: Qt.size(root.output.width, root.output.height)
      widgetIndex: 0
      widgetData: root.rows(root.owner)[0] ?? ({
                                                 id: "AppShortcut"
                                               })
    }
  }

  function check(ok, message) {
    if (!ok)
      throw new Error("desktop placement commands: " + message);
  }
  function fail(error) {
    console.error(String(error));
    Qt.exit(2);
  }
  function waitFor(description, predicate, callback) {
    waitingFor = description;
    condition = predicate;
    next = callback;
  }
  Timer {
    interval: 10
    running: root.condition !== null
    repeat: true
    onTriggered: {
      try {
        if (root.condition()) {
          const callback = root.next;
          root.condition = null;
          callback();
        }
      } catch (error) {
        root.fail(error);
      }
    }
  }
  Timer {
    interval: 25000
    running: true
    onTriggered: root.fail("waiting for " + root.waitingFor)
  }

  function rows(name) {
    return DesktopWidgetRegistry.getWidgetsForMonitor(name);
  }
  function settled() {
    const session = Settings.createRecordListEditor(["desktopWidgets", "monitorWidgets"], []);
    if (!session || session.waited)
      return false;
    session.detach();
    return true;
  }
  function shortcut(fields) {
    return Object.assign({
                           id: "AppShortcut",
                           appId: "vim",
                           scale: 1,
                           showLabel: false,
                           x: 300,
                           y: 300
                         }, fields);
  }
  function seed(primary, secondary, grid) {
    Settings.data.desktopWidgets.gridSnap = grid;
    Settings.data.desktopWidgets.monitorWidgets = [
          {
            name: owner,
            widgets: primary
          },
          {
            name: otherOwner,
            widgets: secondary
          }
        ];
  }
  function start() {
    if (started || !Settings.isLoaded || !owner || !otherOwner)
      return;
    started = true;
    try {
      if (mode === "restart") {
        const monitors = Settings.data.desktopWidgets.monitorWidgets;
        check([owner, otherOwner].every(name => monitors.some(row => row.name === name && row.widgets.length === 1 && row.widgets[0].id === "AppShortcut" && row.widgets[0].screenPlacement)), "expected both owners and their converted shortcuts on restart");
        check(monitors.every(row => row.widgets.every(widget => widget.screenPlacement)), "migration lost on restart");
        check(monitors.some(row => row.widgets.some(widget => widget.customLabel === "Saved during mount" && widget.appId === "vim")), "shortcut edit lost on restart");
        pass();
      } else if (mode === "gesture-restart") {
        check(rows(owner).length === 1 && rows(otherOwner).length === 1, "drag or sibling row missing after restart");
        const primary = rows(owner)[0];
        const sibling = rows(otherOwner)[0];
        check(primary.id === "AppShortcut" && primary.x === 460 && primary.y === 1120 && primary.screenPlacement?.xOffset === 460, "drag anchor lost on restart");
        check(sibling.id === "AppShortcut" && sibling.y === 900 && sibling.screenPlacement?.viewportHeight === 1080, "sibling anchor lost on restart");
        console.log("desktop placement commands: " + mode + " PASS");
        Qt.exit(0);
      } else if (mode === "editor") {
        seed([], [shortcut({})], false);
        waitFor("tab insertion owner", () => tab.item && settled(), openShortcut);
      } else if (mode === "unmeasured") {
        waitFor("partially visible native shortcut", () => settled() && mountedWidget(owner, 0)?.desktopViewport?.height === 1200, registerLateWidget);
      } else if (mode === "gesture") {
        DesktopWidgetRegistry.editMode = true;
        waitFor("primary drag target and shrunk sibling", () => settled() && mountedWidget(owner, 0)?.y === 1120 && mountedWidget(otherOwner, 0)?.desktopViewport?.height === 540, observeGesture);
      } else if (mode === "save-failure") {
        waitFor("settled legacy shortcut", settled, () => blockSave.running = true);
      } else {
        check(mode === "reset", "unknown mode");
        seed([shortcut({
                         scale: 4,
                         screenPlacement: {
                           xAnchor: "start",
                           yAnchor: "start",
                           xOffset: 240,
                           yOffset: 10,
                           viewportWidth: 640,
                           viewportHeight: 360
                         }
                       })], [], true);
        waitFor("scaled reset delegate", () => settled() && resetWidget.item?.widgetScale === 4, resetShortcut);
      }
    } catch (error) {
      fail(error);
    }
  }
  function observeGesture() {
    check(!rows(owner)[0].screenPlacement, "drag must start on a legacy shortcut");
    console.log("gesture: ready to press");
    waitFor("press-time drag capture", () => mountedWidget(owner, 0)?.isDragging, function () {
      console.log("gesture: captured");
      waitFor("sibling viewport growth", () => mountedWidget(otherOwner, 0)?.desktopViewport?.height === 1080, function () {
        const sibling = rows(otherOwner)[0];
        // Drive the same command deterministically if the mount has not submitted yet.
        DesktopWidgetRegistry.migrateMountedPlacement(otherOwner, otherOwner, [
                                                        {
                                                          row: sibling,
                                                          savedRect: Qt.rect(300, 900, 80, 80),
                                                          placement: sibling.screenPlacement ?? null
                                                        }
                                                      ], Qt.size(1920, 1080));
        waitFor("sibling migration decision to settle", settled, function () {
          check(mountedWidget(owner, 0)?.isDragging, "primary drag capture was replaced by the sibling mount");
          check(!rows(otherOwner)[0].screenPlacement, "sibling migration published during an active drag");
          console.log("gesture: ready to drop");
          waitFor("drop and deferred sibling migration", () => settled() && rows(owner)[0]?.x === 460 && rows(owner)[0]?.screenPlacement && rows(otherOwner)[0]?.screenPlacement, function () {
            check(mountedWidget(owner, 0)?.x === 460 && mountedWidget(owner, 0)?.y === 1120, "saved drag did not render");
            console.log("desktop placement commands: gesture PASS");
            // The driver waits on both commands' own persistence.
            waitFor("drop and migration selected saves", () => saveCount >= 2, function () {
              check(saveCount === 2, "expected one save for the drop and one for the sibling migration");
              Qt.exit(0);
            });
          });
        });
      });
    });
  }
  function mountedWidget(outputName, index) {
    const window = desktop.item?.instances.find(loader => loader.modelData.name === outputName)?.item;
    // The desktop host reparents the loaded item into its paint container.
    function find(item) {
      if (item instanceof Desktop.DraggableDesktopWidget && item.widgetIndex === index)
        return item;
      for (const child of item.children) {
        const match = find(child);
        if (match)
          return match;
      }
      return null;
    }
    return window ? find(window.contentItem) : null;
  }
  function checkPartialShortcut() {
    const item = mountedWidget(owner, 0);
    check(item?.x === 300 && item.y === 1140 && item.width === 80 && item.height === 80, "unmeasured sibling moved the native shortcut to " + item?.displayedRect.y);
  }
  function registerLateWidget() {
    checkPartialShortcut();
    check(!mountedWidget(owner, 1) && rows(owner).every(row => !row.screenPlacement), "converted before the plugin mounted");
    const id = "placement-fixture";
    const pluginFile = Qt.resolvedUrl("Scripts/dev/fixtures/PlacementFixtureWidget.qml");
    const component = Qt.createComponent(pluginFile);
    const directory = Settings.configDir + "fixture-plugin";
    check(component.status === Component.Ready, component.errorString());
    Service._openSettingsOwner(id, function (settingsOwner) {
      try {
        check(settingsOwner !== null, "fixture plugin owner failed to open");
        checkPartialShortcut();
        check(rows(owner).every(row => !row.screenPlacement), "converted while the plugin was still unregistered");
        desktopSettingsFile.reload();
        desktopSettingsFile.waitForJob();
        const diskRows = JSON.parse(desktopSettingsFile.text()).monitorWidgets.find(row => row.name === owner).widgets;
        check(diskRows.length === 2 && diskRows.every(row => !row.screenPlacement), "migration wrote before the plugin mounted");
        const api = Service.createPluginAPI(id, {
                                              id: id
                                            }, settingsOwner, {}, {}, {}, I18n.langCode, directory);
        LifecycleFixtures.PluginLifecycleFixture.replace(Object.assign({}, Service.loadedPlugins, {
                                                                         [id]: {
                                                                           api: api
                                                                         }
                                                                       }));
        check(DesktopWidgetRegistry.registerPluginWidget(id, component, {}), "late plugin registration failed");
        waitFor("both placed widgets to migrate", () => saveCount > 0 && settled() && mountedWidget(owner, 1)?.desktopViewport && rows(owner).every(row => row.screenPlacement), function () {
          checkPartialShortcut();
          const plugin = mountedWidget(owner, 1);
          check(plugin.x === 500 && plugin.y === 300 && plugin.width === 80 && plugin.height === 80, "new plugin moved during conversion");
          console.log("desktop placement commands: unmeasured PASS");
          Qt.exit(0); // The Python driver checks the migration's own write, not a fixture save.
        });
      } catch (error) {
        fail(error);
      }
    }, directory);
  }
  function openShortcut() {
    PanelService.registerPopupMenuWindow(output, popupHost);
    check(tab.item._createAndEditAppShortcut(), "actual tab shortcut insertion refused");
    waitFor("the shortcut settings dialog", () => DesktopWidgetRegistry.currentSettingsDialog?.visible, editDuringMount);
  }
  function editDuringMount() {
    const dialog = DesktopWidgetRegistry.currentSettingsDialog;
    check(rows(owner).length === 1 && !rows(owner)[0].screenPlacement, "tab must capture the new row before the test mount");
    // A change on the other monitor still publishes the same atomic leaf.
    const sibling = rows(otherOwner)[0];
    DesktopWidgetRegistry.migrateMountedPlacement(otherOwner, otherOwner, [
                                                    {
                                                      row: sibling,
                                                      savedRect: Qt.rect(300, 300, 80, 80),
                                                      placement: null
                                                    }
                                                  ], Qt.size(otherOutput.width, otherOutput.height));
    Settings.data.desktopWidgets.enabled = true;
    waitFor("migration request to settle", settled, function () {
      dialog.queueSettings({
                             appId: "vim",
                             customLabel: "Saved during mount"
                           });
      dialog.saveAndClose();
      waitFor("editor save or conflict", () => dialog.saveFailed || DesktopWidgetRegistry.currentSettingsDialog === null, function () {
        check(DesktopWidgetRegistry.currentSettingsDialog === null, "placement migration made the captured shortcut save stale");
        waitFor("both mounts to convert after closing", () => rows(owner)[0]?.screenPlacement && rows(otherOwner)[0]?.screenPlacement, pass);
      });
    });
  }
  function resetShortcut() {
    resetWidget.item.captureContextMenuAction()("reset");
    waitFor("reset scale and its published row", () => settled() && resetWidget.item?.widgetScale === 1, function () {
      const rect = resetWidget.item.displayedRect;
      const row = rows(owner)[0];
      check(rect.x === 100 && rect.y === 108 && rect.width === 80 && rect.height === 90, "reset displayed " + JSON.stringify(rect) + " with " + JSON.stringify(row));
      check(row.x === 100 && row.y === 108 && row.scale === 1, "reset changed the default grid position");
      Settings.data.desktopWidgets.enabled = true;
      waitFor("measured reset placement", () => rows(owner)[0]?.screenPlacement, function () {
        const placement = rows(owner)[0].screenPlacement;
        check(placement.xAnchor === "start" && placement.yAnchor === "center" && placement.xOffset === 100 && placement.yOffset === 108 - (output.height - 90) / 2 && placement.viewportWidth === output.width && placement.viewportHeight === output.height, "measured reset anchor: " + JSON.stringify(placement));
        const converted = resetWidget.item.displayedRect;
        check(converted.x === 100 && converted.y === 108, "measured reset moved after conversion");
        pass();
      });
    });
  }
  function pass() {
    Settings.saveResult(function (result) {
      try {
        check(result.status !== "failed", "save receipt");
        console.log("desktop placement commands: " + mode + " PASS");
        Qt.exit(0);
      } catch (error) {
        fail(error);
      }
    });
  }
  Connections {
    target: Settings
    function onSettingsSaveCompleted(result) {
      if (root.mode === "save-failure" && result.operation === "saveSelected") {
        try {
          root.check(result.status === "failed" && result.error?.code, "migration save did not fail");
          root.check(root.rows(root.owner)[0]?.screenPlacement, "failed save lost admitted anchor");
          console.log("migration save: receipt", result.error.code);
          Qt.callLater(function () {
            console.log("desktop placement commands: save-failure PASS");
            Qt.exit(0);
          });
        } catch (error) {
          root.fail(error);
        }
      }
      if (result.operation === "saveSelected" && result.status !== "failed")
        root.saveCount++;
    }
    function onSettingsLoaded() {
      root.start();
    }
  }
  Component.onCompleted: start()
}
