import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root

  readonly property string pluginId: Quickshell.env("WORKING_COPY_TEST_KEY")
  readonly property string otherId: "working-copy-control"
  readonly property string installed: Settings.configDir + "plugins/" + pluginId + "/1.0.0"
  readonly property string revisions: Quickshell.env("WORKING_COPY_TEST_REVISIONS")
  readonly property string copyA: revisions + '/revision "A"#1'
  readonly property string copyB: revisions + '/revision "B"'
  property string phase: "base"
  property var other: null
  property int reloads: 0
  property var firstRuntime: null

  SettingsBootstrap {}
  Window {
    id: surface
    width: 240
    height: 120
    visible: true
    title: "Plugin working-copy regression"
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
    const pools = WallpaperProviderRegistry.availablePools().filter(pool => pool.pluginId === root.pluginId);
    root.check(pools.length === 1 && pools[0].label === label && pools[0].dir === dir, "one wallpaper pool serves " + dir);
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
    }
  }

  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      if (root.other !== null)
        root.check(root.snapshotOther() === root.other, "unrelated directory and URLs unchanged throughout");
      if (!Service.canPresentPlugin(root.pluginId))
        return;
      const view = Service.getPluginAPI(root.pluginId)?.mainInstance;
      if (!view?.imageReady)
        return;
      if (root.phase === "base") {
        if (!Service.canPresentPlugin(root.otherId))
          return;
        root.other = root.snapshotOther();
        root.checkRuntime(view, root.installed, "base");
        root.check(typeof Service.setPluginWorkingCopy === "function", "working-copy API is present");
        root.firstRuntime = view;
        root.phase = "serve";
        root.check(Service.setPluginWorkingCopy(root.pluginId, root.copyA), "select revision A");
      } else if (root.phase === "serve" && root.reloads === 1) {
        root.checkRuntime(view, root.copyA, "kid");
        root.checkAssets(String.fromCodePoint(0xea01), "Nested", root.copyA + "/wallpapers/Nested");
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
        root.checkAssets(String.fromCodePoint(0xea02), "Working copy regression fixture", root.copyB + "/wallpapers");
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
        root.checkAssets(String.fromCodePoint(0xea03), "Working copy regression fixture", root.installed + "/wallpapers");
        root.check(Registry.pluginWorkingCopy(root.pluginId) === "", "registry cleared the copy");
        root.pass("clear");
        root.pass("untouched");
        root.phase = "done";
        Qt.exit(0);
      }
    }
  }

  Timer {
    interval: 20000
    running: true
    onTriggered: root.check(false, "watchdog in " + root.phase)
  }
}
