import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Plugins

ShellRoot {
  id: root

  readonly property string fixtureRoot: Quickshell.env("FILE_PREVIEW_ROOT")
  readonly property string fileKey: "file:preview-regression"
  property var host: null
  property var released: []
  property var edited: null
  property string phase: "setup"

  SettingsBootstrap {}

  Window {
    id: window
    width: 400
    height: 300
    visible: true
  }

  Component.onCompleted: Service.pluginContainer = window.contentItem

  function check(ok, message) {
    if (ok)
      return;
    console.error("FILE_PREVIEW_ASSERT|" + message);
    Qt.exit(2);
    throw new Error(message);
  }

  function pass(name) {
    console.log("FILE_PREVIEW_PASS|" + name);
  }

  function checkInventory() {
    check(!Registry.getPluginManifest(fileKey) && !Service.getPluginAPI(fileKey), "file key never becomes an installed plugin");
    check(Service.pluginSurfaces(fileKey, host.surfaceOwner).length === 0, "file preview never becomes a plugin surface row");
  }

  function submit(name) {
    check(host.requestFileRevision({
                                     root: fixtureRoot + "/" + name,
                                     relativeFile: "Preview.qml",
                                     revisionId: name,
                                     requestId: "request-" + name
                                   }, function folderSafe(request) {
                                     root.check(request.pluginKey === root.fileKey && request.requestId === "request-" + request.revisionId, "release correlates to the file request");
                                     root.released.push(request.revisionId);
                                   }), "file request submitted: " + name);
  }

  function rendered() {
    for (const lease of host.children) {
      for (const item of lease.children) {
        if (item.visible && item.color !== undefined)
          return item;
      }
    }
    return null;
  }

  function checkRectangle(width, height, color) {
    const item = rendered();
    check(item && item.width === width && item.height === height && item.color === Qt.color(color), "visible Rectangle has the revision's dimensions and color");
    check(host.preferredWidth === width && host.preferredHeight === height, "host inherits the Rectangle's implicit size");
    check(!("pluginApi" in item), "plain Rectangle has no added pluginApi property");
    return item;
  }

  function start() {
    const factory = Qt.createComponent("Services/Plugins/PluginSurfaceHost.qml");
    check(factory.status === Component.Ready, factory.errorString());
    host = factory.createObject(window.contentItem, {
                                  pluginKey: fileKey,
                                  entryPoint: "desktopWidget",
                                  hostId: "file-preview-probe",
                                  context: {
                                    screen: "host-screen",
                                    widgetData: {
                                      id: "host-data"
                                    }
                                  }
                                });
    check(host !== null, "file preview host constructed");
    if (typeof host.requestFileRevision !== "function") {
      console.log("FILE_PREVIEW_MISSING");
      Qt.exit(3);
      return;
    }
    const units = Qt.createComponent("Scripts/dev/fixtures/plugin-surface-host-units.qml");
    check(units.status === Component.Ready, units.errorString());
    const checks = units.createObject(root);
    checks.runFileAdmission(root.check, host);
    checks.destroy();
    phase = "escape";
    submit("escape");
  }

  function advance() {
    if (phase === "setup") {
      if (Service.canPresentPlugin("surface-control"))
        start();
      return;
    }
    checkInventory();
    const receipt = host.receipt;
    if (phase === "escape" && receipt?.outcome === "refused" && released.includes("escape")) {
      check(receipt.entries[0].phase === "admission" && !rendered(), "symlink escape refused before mount");
      pass("admission");
      phase = "plain";
      submit("plain");
    } else if (phase === "plain" && receipt?.outcome === "loaded") {
      check(receipt.entries.length === 1 && receipt.entries[0].relativeEntryFile === "Preview.qml" && receipt.servingRevisionId === "plain" && receipt.requestId === "request-plain", "file receipt identifies the staged entry");
      checkRectangle(200, 100, "orange");
      check(!released.includes("plain"), "serving plain revision still held");
      pass("plain");
      phase = "edited";
      submit("edited");
    } else if (phase === "edited" && receipt?.outcome === "loaded" && released.includes("plain")) {
      check(receipt.servingRevisionId === "edited", "staged edit became serving revision");
      edited = checkRectangle(240, 120, "teal");
      check(!released.includes("edited"), "serving edited revision still held");
      pass("edited");
      phase = "broken";
      submit("broken");
    } else if (phase === "broken" && receipt?.outcome === "failed" && released.includes("broken")) {
      const entry = receipt.entries[0];
      check(receipt.servingRevisionId === "edited" && rendered() === edited && !released.includes("edited"), "compile error preserves the last good render and hold");
      check(entry.phase === "compile" && entry.errors.some(error => error.relativeFile === "Preview.qml" && error.line === 2), "compile error identifies the staged source line");
      pass("last-good");
      phase = "context";
      submit("context");
    } else if (phase === "context" && receipt?.outcome === "loaded" && released.includes("edited")) {
      const item = rendered();
      check(item && item.pluginApi === null && item.reachedApiIsNull, "root and reached file read null pluginApi");
      check(item.screen === "source-screen" && item.widgetData.id === "source-data", "initial file context comes from the source");
      host.context = {
        screen: "updated-screen",
        widgetData: {
          id: "updated-data"
        }
      };
      check(item.screen === "source-screen" && item.widgetData.id === "source-data", "context changes do not write to a file preview");
      phase = "bare";
      submit("bare");
    } else if (phase === "bare" && receipt?.outcome === "loaded" && released.includes("context")) {
      const item = checkRectangle(200, 100, AtmoColor.mPrimary);
      check(item.contextIsNull && item.fontSize === Style.fontSizeM, "unqualified pluginApi resolves without a declaration and normal imports work");
      pass("context");
      phase = "multiline";
      submit("multiline");
    } else if (phase === "multiline" && receipt?.requestId === "request-multiline" && receipt.outcome === "failed") {
      check(false, "multiline required pluginApi prevented creation: " + JSON.stringify(receipt.entries));
    } else if (phase === "multiline" && receipt?.outcome === "loaded" && released.includes("bare")) {
      const item = rendered();
      check(receipt.servingRevisionId === "multiline" && item && item.color === Qt.color("purple") && item.pluginApi === null, "preview with multiline required property mounts with null pluginApi");
      pass("multiline-context");
      phase = "release";
      host.release();
      check(!rendered() && !released.includes("multiline"), "teardown precedes the final folder-safe callback");
    } else if (phase === "release" && released.includes("multiline")) {
      check(released.slice().sort().join(",") === "bare,broken,context,edited,escape,multiline,plain" && !rendered(), "every staged hold released once");
      host.destroy();
      pass("release");
      Qt.quit();
    }
  }

  Timer {
    interval: 30
    running: true
    repeat: true
    onTriggered: root.advance()
  }
}
