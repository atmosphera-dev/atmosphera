import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Wallpaper
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root

  readonly property string pluginId: Quickshell.env("WORKING_COPY_TEST_KEY")
  readonly property string otherId: "working-copy-control"
  readonly property string installed: Settings.configDir + "plugins/" + pluginId + "/1.0.0"
  readonly property string revisions: Quickshell.env("WORKING_COPY_TEST_REVISIONS")
  readonly property string copyA: revisions + '/revision "A"#1%'
  readonly property string copyB: revisions + '/revision "B"'
  property string phase: "base"
  property var other: null
  property int reloads: 0
  property var firstRuntime: null
  property string outputName: "Virtual-1"
  property string query: "initial"
  property var targetResults: null

  SettingsBootstrap {}
  Window {
    id: surface
    width: 240
    height: 120
    visible: true
    title: "Plugin working-copy regression"

    WallpaperSourceView {
      id: wallpapers
      anchors.fill: parent
      source: WallpaperSources.sourceForKey(root.pluginId)
      screenName: root.outputName
      filterText: root.query
      active: !!source
      allOutputs: false
      appearance: "dark"
      hostId: "working-copy-wallpaper"
    }
  }

  function check(ok, message) {
    if (!ok) {
      console.error("WORKING_COPY_ASSERT: " + message);
      Qt.exit(2);
      throw new Error(message);
    }
  }

  function pass(name) {
    console.log("WORKING_COPY_PASS: " + name);
  }

  function snapshotOther() {
    return JSON.stringify([Registry.getPluginDir(root.otherId), Registry.pluginFileUrl(root.otherId, "Main.qml"), Registry.pluginFileUrl(root.otherId, "pixel.svg")]);
  }

  function checkRuntime(view, dir, text) {
    check(view.labelVisible && view.labelText === text, "visible sibling text: " + text);
    check(view.utilMarker === text + "-js", "sibling JavaScript import: " + text);
    check(view.imageReady && Registry.pluginPathForUrl(view.imageSource) === dir + "/pixel.svg", "decoded sibling image: " + text);
    check(view.pluginApi.pluginDir === dir && Registry.getPluginDir(root.pluginId) === dir, "serving directory: " + text);
  }

  function reject(kind, candidate) {
    console.log("WORKING_COPY_REJECT: " + kind);
    const api = Service.getPluginAPI(root.pluginId);
    check(Service.setPluginWorkingCopy(root.pluginId, candidate) === false, "refusal: " + kind);
    check(Registry.pluginWorkingCopy(root.pluginId) === root.copyB && Registry.getPluginDir(root.pluginId) === root.copyB && Service.getPluginAPI(root.pluginId) === api, "refusal leaves the runtime and directory alone: " + kind);
    check(root.snapshotOther() === root.other, "refusal leaves the other plugin alone: " + kind);
  }

  function checkAssets(icon, label, dir) {
    const set = IconRegistry.iconSets[root.pluginId];
    const glyph = IconRegistry.resolve("working-copy-test");
    root.check(set?.fontName && glyph?.char === icon && glyph.fontFamily === set.fontName, "icon and plugin font resolved from " + dir);
    checkRuntime(wallpapers.item, dir, label);
    const views = Service.pluginSurfaces(root.pluginId).filter(row => row.entryPoint === "wallpapers");
    root.check(views.length === 1 && views[0].revisionId === dir && views[0].status === "instantiated", "one mounted wallpaper revision serves " + dir);
    root.check(wallpapers.item.screenName === root.outputName && wallpapers.item.filterText === root.query && wallpapers.item.active, "current context delivered: " + label);
  }

  Component.onCompleted: Service.pluginContainer = surface.contentItem

  Connections {
    target: Service
    function onPluginReloaded(id) {
      root.check(id === root.pluginId, "reload scoped to the edited plugin");
      ++root.reloads;
    }
    function onPluginUnloaded(id) {
      root.check(id !== root.otherId, "unrelated runtime was not retired");
      root.check(!Service.pluginSurfaces(id).some(row => row.entryPoint === "wallpapers"), "unload removed the mounted observation before publication");
    }
  }

  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      if (root.other !== null)
        root.check(root.snapshotOther() === root.other, "unrelated directory and URLs unchanged throughout");
      if (root.phase === "disable") {
        root.check(!wallpapers.item && !WallpaperSources.sourceForKey(root.pluginId), "disable removes the mounted view and source row");
        root.pass("disable");
        root.pass("untouched");
        root.phase = "done";
        Qt.exit(0);
        return;
      }
      if (!Service.canPresentPlugin(root.pluginId))
        return;
      const view = Service.getPluginAPI(root.pluginId)?.mainInstance;
      if (!view?.imageReady || !wallpapers.item?.imageReady)
        return;
      if (root.phase === "base") {
        if (!Service.canPresentPlugin(root.otherId))
          return;
        if (!root.targetResults) {
          root.targetResults = {};
          const api = wallpapers.item.pluginApi.wallpaper;
          api.request("", {
                        screen: "other-output",
                        slot: "light",
                        scope: "output"
                      }, result => root.targetResults.conflict = result);
          api.request("", {
                        screen: root.outputName,
                        slot: "dark"
                      }, result => root.targetResults.match = result);
          api.request("", undefined, result => root.targetResults.defaultTarget = result);
          return;
        }
        if (!root.targetResults.conflict || !root.targetResults.match || !root.targetResults.defaultTarget)
          return;
        root.check(root.targetResults.conflict.ok === false && root.targetResults.conflict.reason === "target-conflict", "conflicting mounted destination refused: " + JSON.stringify(root.targetResults));
        root.check(root.targetResults.match.reason === "empty-source" && root.targetResults.defaultTarget.reason === "empty-source", "default and same-target reach writer");
        root.pass("targets");
        root.other = root.snapshotOther();
        root.checkRuntime(view, root.installed, "base");
        root.check(JSON.stringify(wallpapers.item.initialContext) === '["Virtual-1","initial",true]', "context delivered before completion");
        const mounted = wallpapers.item;
        root.query = "new query";
        root.outputName = "Virtual-2";
        root.check(wallpapers.item === mounted && mounted.filterText === root.query && mounted.screenName === root.outputName, "live context does not remount the view");
        root.check(typeof Service.setPluginWorkingCopy === "function", "working-copy API is present");
        root.firstRuntime = view;
        root.phase = "serve";
        root.check(Service.setPluginWorkingCopy(root.pluginId, root.copyA), "select revision A");
      } else if (root.phase === "serve" && root.reloads === 1) {
        root.checkRuntime(view, root.copyA, "kid");
        root.checkAssets(String.fromCodePoint(0xea01), "kid", root.copyA);
        root.check(Registry.pluginWorkingCopy(root.pluginId) === root.copyA, "registry selected A");
        root.check(Registry.getInstalledPluginDir(root.pluginId) === root.installed, "installed directory unchanged for A");
        root.pass("serve");
        root.check(Service.setPluginWorkingCopy(root.pluginId, root.copyA), "reselect current directory");
        root.check(Service.canPresentPlugin(root.pluginId) && root.reloads === 1, "same directory does not request reload");
        root.phase = "revision";
        root.check(Service.setPluginWorkingCopy(root.pluginId, root.copyB), "select revision B");
      } else if (root.phase === "revision" && root.reloads === 2) {
        root.check(view !== root.firstRuntime, "runtime was replaced in the same process");
        root.checkRuntime(view, root.copyB, "kid2");
        root.checkAssets(String.fromCodePoint(0xea02), "kid2", root.copyB);
        root.check(Registry.getInstalledPluginDir(root.pluginId) === root.installed, "installed directory unchanged for B");
        root.pass("revision");
        root.reject("relative", "revision A#1");
        root.reject("missing", root.revisions + "/missing");
        root.reject("no-manifest", root.revisions + "/no-manifest");
        root.reject("wrong-id", root.revisions + "/wrong-id");
        root.pass("reject");
        root.phase = "clear";
        root.check(Service.clearPluginWorkingCopy(root.pluginId), "clear working copy");
      } else if (root.phase === "clear" && root.reloads === 3) {
        root.checkRuntime(view, root.installed, "base");
        root.checkAssets(String.fromCodePoint(0xea03), "base", root.installed);
        root.check(Registry.pluginWorkingCopy(root.pluginId) === "", "registry cleared the copy");
        root.pass("clear");
        root.phase = "disable";
        root.check(Service.disablePlugin(root.pluginId), "disable the mounted plugin");
      }
    }
  }

  Timer {
    interval: 20000
    running: true
    onTriggered: root.check(false, "watchdog in " + root.phase)
  }
}
