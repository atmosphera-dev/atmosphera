import QtQuick
import Quickshell
import "Commons" as FixtureCommons
import "Helpers/OwnedProcess.js" as OwnedProcess
import qs.Services
import qs.Services.Plugins

ShellRoot {
  id: root

  readonly property string work: Quickshell.env("RETENTION_WORK")
  readonly property string target: Quickshell.env("RETENTION_TARGET")
  readonly property string owner: "retention-owner"
  readonly property bool reloadCase: Quickshell.env("RETENTION_CASE") === "owner-reload"
  property string step: "startup"
  property var notices: []
  property var stale: null
  property var originalOwner: null

  FixtureCommons.SettingsBootstrap {}

  Window {
    id: surface
    width: 200
    height: 100
    visible: true
  }

  Component.onCompleted: {
    Version.versionKnown = true;
    Service.pluginContainer = surface.contentItem;
  }

  function check(condition, message) {
    if (!condition) {
      console.log("UPDATE_RETENTION_FAIL: " + message);
      Qt.exit(2);
    }
    return condition;
  }

  function pass(message) {
    console.log("UPDATE_RETENTION_PASS: " + message);
  }

  function main(key) {
    return Service.getPluginAPI(key)?.mainInstance;
  }

  function run(command, callback) {
    OwnedProcess.run(root, command, null, callback);
  }

  function update(version, after) {
    root.run(["python3", root.work + "/next-version.py", root.work + "/catalog/retention-target", version], function (result) {
      if (!root.check(result.success, "could not change catalog payload: " + result.stderr))
        return;
      root.check(Service.updatePlugin(root.target, function (ok, error) {
        if (root.check(ok && !error && Registry.getPluginManifest(root.target)?.version === version, "update did not select " + version + ": " + error))
          after();
      }), "update not admitted: " + version);
    });
  }

  function register(updated) {
    return root.check(Service.registerUpdateInterceptor(root.owner, {
                                                          claim: event => event.pluginId === root.target,
                                                          updated: updated
                                                        }), "interceptor registration failed");
  }

  function capture(events, after) {
    root.run(["cat"].concat(events.map(event => event.installedDir + "/marker")), function (result) {
      if (root.check(result.success && result.stdout === events.map(event => event.newVersion).join(""), "claimed payload bytes missing: " + result.stderr))
        after();
    });
  }

  function slowOwner() {
    root.update("1.1.0", function () {
      root.update("1.2.0", function () {
        root.update("1.3.0", function () {
          const events = root.notices;
          if (!root.check(events.map(e => e.newVersion).join(",") === "1.1.0,1.2.0,1.3.0", "unexpected event order"))
            return;
          root.capture(events, function () {
            root.pass("both payloads survive successive updates");
            if (!root.check(events.every(e => typeof e.acknowledge === "function"), "no acknowledgement API"))
              return;
            // Advance the disk selection again to prove normal collection also
            // skips the *other* outstanding capture after the first release.
            events[0].acknowledge();
            root.update("1.4.0", function () {
              root.capture([events[1], events[2], events[3]], function () {
                root.step = "await-pruning";
              });
            });
          });
        });
      });
    });
  }

  function reloaded(event) {
    if (!root.check(event.oldVersion === "1.0.0" && event.newVersion === "1.1.0", "redelivery was not the held event"))
      return;
    root.capture([event], function () {
      root.pass("pending event redelivered");
      // This delivery was in-flight at reload. Unregister it after capture
      // has started, re-register, and exercise the old handle after transfer.
      root.stale = event;
      Service.unregisterUpdateInterceptor(root.owner);
      root.register(function (fresh) {
        if (fresh.newVersion !== "1.1.0")
          return;
        if (!root.check(fresh !== root.stale && typeof root.stale.acknowledge === "function", "delivery handle was reused"))
          return;
        root.stale.acknowledge();
        root.update("1.2.0", function () {
          root.update("1.3.0", function () {
            root.capture([fresh], function () {
              fresh.acknowledge();
              root.pass("old callback cannot release redelivery");
              Qt.exit(0);
            });
          });
        });
      });
    });
  }

  function reinstallReleased() {
    root.update("1.2.0", function () {
      const folder = root.notices[3].installedDir.replace(/\/1\.4\.0$/, "");
      root.run(["cat", folder + "/.versions.json"], function (result) {
        if (!root.check(result.success && Object.values(JSON.parse(result.stdout).captures || {}).every(record => record.version !== "1.2.0"), "reinstall resurrected an expired capture"))
          return;
        root.pass("released capture expires before version reuse");
        root.register(function (event) {
          if (event.newVersion === "1.5.0" && event.oldVersion === "1.2.0")
            return; // The new claim made below, not a redelivery.
          if (!root.check(event.newVersion === "1.4.0", "redelivered a pruned payload: " + event.newVersion))
            return;
          // The active/previous pair was independently keeping 1.4.0. Move
          // past it before remove so surviving bytes would prove a leaked hold.
          root.update("1.5.0", function () {
            root.capture([event], function () {
              root.check(Service.uninstallPlugin(root.target, function (ok, error) {
                if (!root.check(ok && !error && !Registry.isPluginDownloaded(root.target), "target uninstall failed: " + error))
                  return;
                event.acknowledge();
                root.run(["test", "!", "-d", event.installedDir], function (removed) {
                  if (root.check(removed.success, "target removal did not release the payload")) {
                    root.pass("target removal releases outstanding captures");
                    Qt.exit(0);
                  }
                });
              }), "target removal not admitted");
            });
          });
        });
      });
    });
  }

  Timer {
    interval: 50
    running: true
    repeat: true
    onTriggered: {
      if (root.step === "startup" && root.main(root.owner) && root.main(root.target) && Service.findAvailablePlugin(root.target)) {
        root.step = "working";
        root.check(Service.setPluginWorkingCopy(root.target, root.work + "/working"), "working copy not admitted");
      } else if (root.step === "working" && root.main(root.target)?.pluginApi.pluginDir === root.work + "/working" && Service.canPresentPlugin(root.target)) {
        root.step = root.reloadCase ? "wait-for-write" : "slow-owner";
        if (!root.register(event => root.notices.push(event)))
          return;
        if (root.reloadCase) {
          root.originalOwner = Service.getPluginAPI(root.owner);
          root.update("1.1.0", function () {
            if (root.check(root.notices.length === 0, "retired interceptor received the old receipt"))
              root.step = "result";
          });
        } else {
          root.slowOwner();
        }
      } else if (root.step === "wait-for-write") {
        root.step = "checking-write";
        root.run(["test", "-f", root.work + "/activation-written"], function (result) {
          if (!result.success) {
            root.step = "wait-for-write";
            return;
          }
          if (!root.check(Registry.getPluginManifest(root.target)?.version === "1.0.0", "activation receipt was not held"))
            return;
          root.check(Service.reloadPlugin(root.owner, function (receipt) {
            if (!root.check(receipt.status === "completed" && root.main(root.owner) && Service.getPluginAPI(root.owner) !== root.originalOwner, "owner did not really unload and reload"))
              return;
            root.pass("owner unloaded before activation receipt");
            if (!root.register(root.reloaded))
              return;
            root.run(["touch", root.work + "/release-receipt"], result => root.check(result.success, "could not release receipt"));
          }), "owner reload not admitted");
        });
      } else if (root.step === "await-pruning") {
        root.step = "checking-prune";
        root.run(["test", "!", "-d", root.notices[0].installedDir], function (result) {
          if (!result.success) {
            root.step = "await-pruning";
            return;
          }
          root.pass("acknowledgement prunes only the unselected payload");
          Service.unregisterUpdateInterceptor(root.owner);
          root.step = "await-unregistered-pruning";
        });
      } else if (root.step === "await-unregistered-pruning") {
        root.step = "checking-unregistered-prune";
        root.run(["test", "!", "-d", root.notices[1].installedDir], function (result) {
          if (!result.success) {
            root.step = "await-unregistered-pruning";
            return;
          }
          root.step = "reinstall-released";
          root.reinstallReleased();
        });
      }
    }
  }

  Timer {
    interval: 22000
    running: true
    onTriggered: root.check(false, root.step === "result" ? "claimed activation completed but the reloaded owner received no event" : "watchdog in " + root.step)
  }
}
