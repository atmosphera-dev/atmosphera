import QtQuick
import Quickshell
import qs.Commons
import qs.Services
import qs.Services.Plugins

ShellRoot {
  id: root

  readonly property string work: Settings.configDir.replace(/config\/$/, "")
  readonly property string owner: "hook-owner"
  property string target: ""
  property string step: "startup"
  property string vote: "false"
  property var liveMain: null
  property var releasePresentation: null
  property int closeCount: 0
  property var claims: []
  property var notices: []

  SettingsBootstrap {}

  Window {
    id: surface
    width: 240
    height: 120
    visible: true
    title: "Plugin update hook regression"
  }

  Component.onCompleted: {
    Version.versionKnown = true; // Use the default shell version, without starting polling.
    Service.pluginContainer = surface.contentItem;
  }

  function check(condition, message) {
    if (!condition) {
      console.log("PLUGIN_UPDATE_HOOK_FAIL: " + message);
      Qt.exit(2);
    }
    return condition;
  }

  function main(key) {
    return Service.getPluginAPI(key)?.mainInstance;
  }

  function installed(version) {
    return Registry.getPluginManifest(root.target)?.version === version;
  }

  function preservesRuntime() {
    return !!root.liveMain && root.main(root.target) === root.liveMain;
  }

  function claim(event) {
    root.claims.push(event);
    if (root.vote === "throw")
      throw new Error("fixture declines by throwing");
    return root.vote === "true";
  }

  function notified(event) {
    root.notices.push(event);
    const updating = root.notices.length === 1;
    const oldVersion = updating ? "1.0.0" : "1.1.0";
    const newVersion = updating ? "1.1.0" : "1.0.0";
    const attempt = root.claims[updating ? 2 : 3];
    if (!root.check(root.step === (updating ? "update" : "rollback") && root.claims.length === (updating ? 3 : 4), "unexpected callback count or order"))
      return;
    if (!root.check(attempt.pluginId === root.target && attempt.oldVersion === oldVersion && attempt.newVersion === newVersion && !("installedDir" in attempt), "wrong claim fields"))
      return;
    if (!root.check(event.pluginId === root.target && event.oldVersion === oldVersion && event.newVersion === newVersion && event.installedDir === Settings.configDir + "plugins/" + root.target + "/" + newVersion, "wrong notification fields"))
      return;
    if (!root.check(root.closeCount === 2 && root.preservesRuntime() && root.installed(newVersion), "claim did not keep the working runtime and presentation while activating"))
      return;
    console.log("PLUGIN_UPDATE_HOOK_PASS: claimed " + root.step);
    if (updating) {
      root.step = "clear";
      root.releasePresentation();
      root.check(Service.clearPluginWorkingCopy(root.target, function (result) {
        const api = Service.getPluginAPI(root.target);
        if (!root.check(!result.ok && root.installed("1.1.0") && Registry.pluginWorkingCopy(root.target) === root.work + "working", "failed clear changed the installed or working selection"))
          return;
        if (!root.check(api?.mainInstance && api.pluginDir === root.work + "working" && api.manifest.version === "1.0.0" && api.manifest.entryPoints.main === "Main.qml", "failed clear did not recover the working runtime with its serving manifest"))
          return;
        console.log("PLUGIN_UPDATE_HOOK_PASS: failed clear restores the serving runtime, not the installed manifest");
        root.liveMain = api.mainInstance;
        root.watchPresentation();
        root.step = "rollback";
        root.check(Service.rollbackPlugin(root.target), "rollback after recovery was rejected");
      }), "notification ran with the replacement still locked");
    } else {
      root.step = "unload";
      Service.disablePlugin(root.owner);
    }
  }

  function watchPresentation() {
    root.releasePresentation = Service.registerPluginPresentation(root.target, function () {
      ++root.closeCount;
      Service.cancelPluginRetirement(root.target); // Keep Editing
    });
  }

  function expectCancellation(vote, then) {
    root.vote = vote;
    const previousCloses = root.closeCount;
    const previousClaims = root.claims.length;
    const previousNotices = root.notices.length;
    root.check(Service.updatePlugin(root.target, function (success, error, result) {
      const claimed = root.step !== "unload";
      if (!root.check(!success && error?.messageKey === "panels.plugins.store-cancelled" && result.status === "cancelled" && root.closeCount === previousCloses + 1 && root.claims.length === previousClaims + Number(claimed) && root.notices.length === previousNotices && root.installed("1.0.0") && root.preservesRuntime(), "Keep Editing did not cancel ("
                      + root.step + ", vote " + vote + ")"))
        return;
      console.log("PLUGIN_UPDATE_HOOK_PASS: " + (claimed ? vote + " preserves cancellation" : "owner unload"));
      then();
    }), "update was rejected before cancellation");
  }

  Timer {
    id: poll
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      if (root.step === "startup") {
        const source = "file://" + root.work + "catalog";
        const targetKey = Registry.generateCompositeKey("hook-target", source);
        const controlKey = Registry.generateCompositeKey("hook-control", source);
        if (!root.main(root.owner) || !root.main(targetKey) || !root.main(controlKey) || !Service.findAvailablePlugin(controlKey))
          return;
        if (!root.check(typeof Service.registerUpdateInterceptor === "function", "interceptor API missing"))
          return;
        root.target = targetKey;
        root.step = "control";
        if (!root.check(Service.registerUpdateInterceptor(root.owner, {
                                                            claim: root.claim,
                                                            updated: root.notified
                                                          }), "registration was rejected"))
          return;
        const initial = root.main(controlKey);
        root.check(Service.updatePlugin(controlKey, function (success, error) {
          if (!root.check(success && !error && !!root.main(controlKey) && root.main(controlKey) !== initial && Service.getPluginAPI(controlKey)?.manifest.version === "1.1.0" && !root.claims.length && !root.notices.length, "no-working-copy update did not bypass the hook and reload"))
            return;
          console.log("PLUGIN_UPDATE_HOOK_PASS: no-copy update bypasses hook and reloads");
          root.step = "working";
          root.check(Service.setPluginWorkingCopy(targetKey, root.work + "working"), "could not select working copy");
        }), "control update not accepted");
      } else if (root.step === "working") {
        const main = root.main(root.target);
        if (!main?.pluginApi.pluginDir.endsWith("/working") || !Service.canPresentPlugin(root.target))
          return;
        root.liveMain = main;
        root.watchPresentation();
        root.step = "decline";
        root.expectCancellation("false", function () {
          root.expectCancellation("throw", function () {
            root.step = "update";
            root.vote = "true";
            root.check(Service.updatePlugin(root.target, function (success, error) {
              root.check(success && !error && root.notices.length >= 1, "claimed update did not complete");
            }), "claimed update not accepted");
          });
        });
      } else if (root.step === "unload" && !root.main(root.owner)) {
        root.expectCancellation("true", function () {
          root.releasePresentation();
          root.check(Service.clearPluginWorkingCopy(root.target, function (result) {
            const api = Service.getPluginAPI(root.target);
            if (!root.check(result.ok && !Registry.pluginWorkingCopy(root.target) && api?.mainInstance && api.pluginDir === Registry.getInstalledPluginDir(root.target) && api.manifest.version === "1.0.0", "clear retry after selecting a healthy version did not serve the installed runtime"))
              return;
            console.log("PLUGIN_UPDATE_HOOK_PASS: clear retry serves the installed runtime");
            Qt.exit(0);
          }), "clear retry was rejected");
        });
        // The cancellation callback must still check that the owner was gone.
        poll.stop();
      }
    }
  }
}
