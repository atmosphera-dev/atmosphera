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
  readonly property bool orderCase: Quickshell.env("RETENTION_CASE") === "ordered-replay"
  property string step: "startup"
  property var notices: []
  property var stale: null
  property var originalOwner: null
  property int replayCompleteCount: 0
  property int deliveriesAtReplayComplete: 0
  property var afterCatalog: null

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

  Connections {
    target: Service
    function onUpdateCheckResultChanged() {
      if (!Service.updateCheckResult || !root.afterCatalog)
        return;
      const ready = root.afterCatalog;
      root.afterCatalog = null;
      ready();
    }
  }

  function update(version, after, reinstall = false) {
    root.run(["python3", root.work + "/next-version.py", root.work + "/catalog/retention-target", version], function (result) {
      if (!root.check(result.success, "could not change catalog payload: " + result.stderr))
        return;
      root.afterCatalog = function () {
        const row = Service.findAvailablePlugin(root.target);
        if (!root.check(row?.version === version, "catalog did not advertise " + version))
          return;
        function finished(ok, error) {
          if (root.check(ok && !error && Registry.getPluginManifest(root.target)?.version === version, "update did not select " + version + ": " + error))
            after();
        }
        // Exercise reuse of a released version via explicit reinstall, not Update.
        const admitted = reinstall ? Service.installPlugin(row, true, finished) : Service.updatePlugin(root.target, finished);
        root.check(admitted, "update not admitted: " + version);
      };
      Service.checkForUpdates();
    });
  }

  function register(updated, replayComplete = null) {
    return root.check(Service.registerUpdateInterceptor(root.owner, {
                                                          claim: event => event.pluginId === root.target,
                                                          updated: updated,
                                                          replayComplete: replayComplete
                                                        }), "interceptor registration failed");
  }

  function startOrderedReplay() {
    root.step = "ordered-first";
    let registered = false;
    if (!root.register(function (event) {
      root.stale = event;
      root.originalOwner = Service.getPluginAPI(root.owner);
      Qt.callLater(() => root.check(Service.reloadPlugin(root.owner, function (receipt) {
        if (!root.check(receipt.status === "completed" && Service.getPluginAPI(root.owner) !== root.originalOwner, "owner did not really reload"))
          return;
        root.step = "ordered-hold";
        root.register(event => root.notices.push(event), function () {
          root.replayCompleteCount++;
          root.deliveriesAtReplayComplete = root.notices.length;
        });
      }), "owner reload not admitted"));
    }, function () {
      // Start the update even on a baseline without the callback, so the
      // ordering assertion still witnesses the original regression.
      if (root.check(registered, "replay completion was synchronous"))
        root.pass("empty replay completes asynchronously");
    }))
      return;
    registered = true;
    root.update("1.1.0", function () {});
  }

  function verifyOrderedReplay() {
    const [replay, rollback, reselect] = root.notices;
    if (!root.check(root.notices.map(e => e.newVersion).join() === "1.1.0,1.0.0,1.1.0", "replay arrived out of activation order: " + root.notices.map(e => e.newVersion).join()))
      return;
    if (!root.check(Number.isSafeInteger(replay.activationId) && replay.activationId === root.stale.activationId && replay.activationId < rollback.activationId && rollback.activationId < reselect.activationId && replay.oldVersion === reselect.oldVersion && replay.installedDir === reselect.installedDir,
                    "replay ID was not stable or fresh reselect was not distinct"))
      return;
    root.pass("replay precedes rollback and fresh reselect");
    if (!root.check(root.replayCompleteCount === 1 && root.deliveriesAtReplayComplete === 3, "missing, premature or repeated replay completion"))
      return;
    root.pass("replay complete follows ordered delivery");
    root.step = "ordered-ack";
    replay.acknowledge();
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
    }, true);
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
        if (root.orderCase) {
          root.startOrderedReplay();
          return;
        }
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
      } else if (root.step === "ordered-hold") {
        root.step = "checking-ordered-hold";
        root.run(["test", "-f", root.work + "/hold-started"], function (result) {
          if (result.success) {
            root.step = "ordered-rollback";
            root.check(Service.rollbackPlugin(root.target), "rollback not admitted");
          } else {
            root.step = "ordered-hold";
          }
        });
      } else if (root.step === "ordered-rollback" && Registry.getPluginManifest(root.target)?.version === "1.0.0" && Service.canPresentPlugin(root.target)) {
        root.step = "ordered-reselect";
        root.update("1.1.0", function () {
          if (!root.check(root.replayCompleteCount === 0, "completion overtook the held replay"))
            return;
          root.step = "ordered-delivery";
          root.run(["touch", root.work + "/release-hold"], result => root.check(result.success, "could not release hold"));
        });
      } else if (root.step === "ordered-delivery" && root.notices.length >= 3) {
        root.verifyOrderedReplay();
      } else if (root.step === "ordered-ack") {
        root.step = "checking-ordered-ack";
        const store = root.stale.installedDir.replace(/\/1\.1\.0$/, "/.versions.json");
        root.run(["cat", store], function (result) {
          if (!root.check(result.success, "could not read on-disk records"))
            return;
          const ids = Object.values(JSON.parse(result.stdout).captures || {}).map(record => record.activationId);
          if (ids.includes(root.stale.activationId)) {
            root.step = "ordered-ack";
          } else if (root.check(ids.sort((a, b) => a - b).join() === root.notices.slice(1).map(e => e.activationId).join(), "old acknowledgement changed newer records")) {
            root.pass("acknowledging replay leaves newer records intact");
            Qt.exit(0);
          }
        });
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
