import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Control
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

ShellRoot {
  id: root

  readonly property string owner: "teardown-owner"
  readonly property string first: "teardown-first"
  readonly property string second: "teardown-second"
  readonly property string ordinary: "teardown-ordinary"
  readonly property string dataDir: Registry.getPluginDataDir(owner)
  property var waiting: []
  property var ipcResult: null
  property int ownerReports: 0
  property int ownerDisables: 0
  property bool monitorDisable: false
  property bool monitorRemove: false
  property var completions: ({})

  SettingsBootstrap {}

  Window {
    id: surface
    width: 840
    height: 640
    visible: true
    title: "Plugin owner teardown regression"
    NPluginSettingsPopup {
      id: popup
      parent: surface.contentItem
    }
  }

  Connections {
    target: ToastService
    function onNotify(title, description, icon, type, duration, actionLabel, actionCallback) {
      if (description.includes(root.owner) && (type === "error" || type === "warning" || type === "notice"))
        ++root.ownerReports;
    }
  }

  Connections {
    target: Service
    function onPluginDisabled(id) {
      if (id !== root.owner)
        return;
      ++root.ownerDisables;
      if (root.monitorDisable && (!root.serves(root.first, "installed") || !root.serves(root.second, "installed")))
        root.fail("owner disabled before both installed targets were serving");
    }
    function onPluginUnloaded(id) {
      if (id === root.owner && root.monitorRemove && (!root.serves(root.first, "installed") || !root.serves(root.second, "installed")))
        root.fail("owner retired for removal before both installed targets were serving");
    }
  }

  Process {
    id: ipc
    stdout: StdioCollector {
      id: reply
    }
    stderr: StdioCollector {
      id: diagnostic
    }
    onExited: (code, status) => {
      const result = root.ipcResult;
      root.ipcResult = null;
      if (code === 0)
        result.resolve(reply.text.trim());
      else
        result.reject(new Error("IPC client failed: " + code + ": " + diagnostic.text.trim()));
    }
  }

  Timer {
    interval: 25
    running: true
    repeat: true
    onTriggered: {
      const jobs = root.waiting;
      root.waiting = [];
      for (const job of jobs) {
        try {
          if (job.test())
            job.resolve();
          else if (Date.now() >= job.until)
            job.reject(new Error("Timed out: " + job.label));
          else
            root.waiting.push(job);
        } catch (error) {
          job.reject(error);
        }
      }
    }
  }

  function check(ok, message) {
    if (!ok)
      throw new Error(message);
  }

  function fail(message) {
    console.error("OWNER_TEARDOWN_FAIL: " + message);
    Qt.exit(2);
  }

  function pass(name) {
    console.log("OWNER_TEARDOWN_PASS: " + name);
  }

  function waitFor(test, label) {
    return new Promise((resolve, reject) => root.waiting.push({
                                                                test,
                                                                label,
                                                                resolve,
                                                                reject,
                                                                until: Date.now() + 4000
                                                              }));
  }

  function main(key) {
    return Service.getPluginAPI(key)?.mainInstance;
  }

  function serves(key, label) {
    const path = label === "working" ? root.dataDir + "/" + key : Registry.getInstalledPluginDir(key);
    const item = root.main(key);
    return item?.value === label && item.pluginApi.pluginDir === path && Registry.getPluginDir(key) === path;
  }

  function setCopy(key, callback) {
    return Service.setPluginWorkingCopy(key, root.dataDir + "/" + key, root.owner, callback);
  }

  function disableIpc(key) {
    return new Promise((resolve, reject) => {
      root.check(!root.ipcResult, "overlapping IPC requests in fixture");
      root.ipcResult = {
        resolve,
        reject
      };
      ipc.command = ["timeout", "5s", "qs", "--no-color", "ipc", "--pid", String(Quickshell.processId), "call", "plugin", "disable", key];
      ipc.running = true;
    });
  }

  function uninstall() {
    return new Promise(resolve => Service.uninstallPlugin(root.owner, (ok, error) => resolve({
                                                                                               ok,
                                                                                               error
                                                                                             })));
  }

  function armCopies() {
    return [root.first, root.second].reduce((chain, key) => chain.then(() => new Promise((resolve, reject) => {
      if (!root.setCopy(key, receipt => {
        try {
          root.check(receipt.ok && !receipt.error && root.serves(key, "working"), "set completion preceded serving " + key);
          resolve();
        } catch (error) {
          reject(error);
        }
      }))
        reject(new Error("set was refused: " + key));
    })), Promise.resolve());
  }

  function keepEditing() {
    const live = root.main(root.first);
    const owner = root.main(root.owner);
    root.check(popup.openPluginSettings(Registry.getPluginManifest(root.first), "settings"), "could not open real Settings");
    return root.waitFor(() => popup.visible && popup.loadedPage(), "Settings page").then(() => {
      popup.loadedPage().edit();
      root.check(popup.dirty, "Settings fixture has no pending edit");
      const reports = root.ownerReports;
      return root.disableIpc(root.owner).then(reply => {
        root.check(reply === "disabling (async): " + root.owner, "wrong dirty owner IPC reply: " + reply);
        return root.waitFor(() => popup.discardPending, "disable prompts to discard target Settings");
      }).then(() => {
        popup.keepEditing();
        return root.waitFor(() => root.ownerReports > reports, "disable cancellation reported");
      });
    }).then(() => {
      root.check(root.main(root.owner) === owner && Registry.isPluginEnabled(root.owner) && root.main(root.first) === live && popup.dirty && popup.visible, "Keep Editing did not cancel owner disable");
      const removal = root.uninstall();
      return root.waitFor(() => popup.discardPending, "remove prompts to discard target Settings").then(() => {
        popup.keepEditing();
        return removal;
      });
    }).then(receipt => {
      root.check(!receipt.ok && receipt.error && root.main(root.owner) === owner && root.main(root.first) === live && popup.dirty && popup.visible && root.serves(root.first, "working"), "Keep Editing did not cancel owner removal");
      return root.dataExists();
    }).then(() => {
      popup.requestClose();
      popup.confirmDiscard();
      return root.waitFor(() => !popup.visible && Service.canPresentPlugin(root.first), "close Settings");
    });
  }

  function dataExists() {
    return new Promise((resolve, reject) => {
      const probe = dataProbe.createObject(root, {
                                             command: ["timeout", "5s", "test", "-f", root.dataDir + "/marker"],
                                             done: code => {
                                               if (code === 0)
                                                 resolve();
                                               else
                                                 reject(new Error("owner data marker is missing"));
                                             }
                                           });
      probe.running = true;
    });
  }

  Component {
    id: dataProbe
    Process {
      id: process
      property var done
      onExited: code => {
        process.done(code);
        process.destroy();
      }
    }
  }

  function busyTarget() {
    const live = root.main(root.first);
    const owner = root.main(root.owner);
    let held = false;
    const release = Service.registerPluginPresentation(root.first, () => {
      held = true;
    });
    root.check(release, "could not hold target retirement");
    const clearing = new Promise(resolve => Service.clearPluginWorkingCopy(root.first, resolve));
    const reports = root.ownerReports;
    return root.waitFor(() => held, "target retirement held").then(() => new Promise(resolve => {
      root.check(!Service.clearPluginWorkingCopy(root.first, resolve, {
                                                   requestId: "busy"
                                                 }), "busy working-copy request rejected");
    })).then(receipt => {
      if (root.missingReceipts(receipt))
        return new Promise(function leaveShell() {});
      root.check(receipt.outcome === "refused" && receipt.requestId === "busy" && receipt.error === "plugin-replacement-in-progress" && receipt.servingRevisionId === root.dataDir + "/" + root.first, "busy receipt preserves serving revision");
      return root.disableIpc(root.owner);
    }).then(reply => {
      root.check(reply !== "disabled: " + root.owner, "busy disable reported success");
      return root.waitFor(() => root.ownerReports > reports, "busy disable reported");
    }).then(() => root.uninstall()).then(receipt => {
      root.check(!receipt.ok && receipt.error && root.main(root.owner) === owner && Registry.isPluginEnabled(root.owner) && root.main(root.first) === live, "busy target did not cancel owner operations");
      Service.cancelPluginRetirement(root.first);
      release();
      return clearing;
    }).then(receipt => {
      root.check(!receipt.ok && receipt.error && root.main(root.first) === live && root.serves(root.first, "working"), "cancelled clear disturbed the selection");
      root.check(receipt.outcome === "cancelled" && receipt.servingRevisionId === root.dataDir + "/" + root.first && receipt.entries.every(entry => entry.status === "not-attempted"), "Keep Editing/cancelled retirement did not load entries");
      return root.dataExists();
    });
  }

  function missingReceipts(receipt) {
    if (receipt.outcome !== undefined || Quickshell.env("M8_RECEIPTS_RED") !== "1")
      return false;
    console.log("M8_MISSING|native working-copy receipt has no revision or outcome");
    Qt.exit(3);
    return true;
  }

  function requestCopy(id, dir, expectedAcceptance = true) {
    return new Promise(resolve => {
      function completed(receipt) {
        root.completions[id] = (root.completions[id] ?? 0) + 1;
        root.check(receipt.requestId === id && receipt.pluginKey === root.first, "completion belongs to " + id);
        resolve(receipt);
      }
      const accepted = dir === null ? Service.clearPluginWorkingCopy(root.first, completed, {
                                                                       requestId: id
                                                                     }) : Service.setPluginWorkingCopy(root.first, dir, root.owner, completed, {
                                                                                                         requestId: id
                                                                                                       });
      root.check(accepted === expectedAcceptance, "working-copy acceptance for " + id);
    });
  }

  function workingCopyReceipts() {
    const live = root.main(root.first);
    return new Promise(resolve => {
      root.check(!Service.setPluginWorkingCopy(root.first, "relative", root.owner, resolve), "invalid working copy accepted");
    }).then(receipt => {
      root.check(!receipt.ok && receipt.error && root.main(root.first) === live && root.serves(root.first, "working"), "refused set disturbed the selection");
      if (root.missingReceipts(receipt))
        return new Promise(function leaveShell() {});
      root.check(receipt.outcome === "refused" && receipt.pluginKey === root.first && receipt.requestedRevisionId === null, "refused native receipt");
      return root.requestCopy("broken", root.dataDir + "/broken");
    }).then(receipt => {
      root.check(!receipt.ok && receipt.error && root.serves(root.first, "working"), "failed set did not restore the previous runtime before completion");
      const errors = receipt.entries.find(entry => entry.entryPoint === "main" && entry.phase === "compile" && entry.status === "failed")?.errors ?? [];
      root.check(receipt.outcome === "failed" && receipt.requestedRevisionId === root.dataDir + "/broken" && receipt.servingRevisionId === root.dataDir + "/" + root.first && errors.some(error => error.relativeFile === "Main.qml") && errors.some(error => error.relativeFile === "Broken.qml" && error.line === 2),
                 "native nested compiler diagnostics survive rollback");
      const serving = root.main(root.first);
      return root.requestCopy("unchanged", root.dataDir + "/" + root.first).then(unchanged => {
        root.check(unchanged.ok && unchanged.outcome === "unchanged" && root.main(root.first) === serving && unchanged.requestedRevisionId === unchanged.servingRevisionId && unchanged.entries.every(entry => entry.status === "not-attempted"), "unchanged selection does not reinstantiate");
        root.check(popup.openPluginSettings(Registry.getPluginManifest(root.first), "settings"), "could not open Settings before clear");
        return root.waitFor(() => popup.visible && popup.loadedPage(), "Settings page before clear");
      });
    }).then(() => {
      popup.loadedPage().edit();
      const clear = root.requestCopy("clear", null);
      return root.waitFor(() => popup.discardPending, "clear prompts to discard dirty settings").then(() => {
        root.check(popup.dirty && popup.visible && root.serves(root.first, "working") && root.completions.clear === undefined, "clear waits for confirmation without changing serving revision");
        popup.confirmDiscard();
        return clear;
      });
    }).then(receipt => {
      root.check(receipt.ok && !receipt.error && root.serves(root.first, "installed"), "clear completion preceded serving the installed copy");
      root.check(receipt.outcome === "loaded" && receipt.requestedRevisionId === receipt.servingRevisionId && receipt.servingRevisionId === Registry.getInstalledPluginDir(root.first) && receipt.entries.some(entry => entry.entryPoint === "main" && entry.status === "instantiated"), "native clear reports installed Main instantiation");
      return root.requestCopy("revert", root.dataDir + "/" + root.first);
    }).then(receipt => {
      root.check(receipt.ok && receipt.outcome === "loaded" && receipt.requestedRevisionId === receipt.servingRevisionId && root.serves(root.first, "working"), "set restores the selected working copy");
    });
  }

  Component.onCompleted: {
    IPCService.init(null);
    Service.pluginContainer = surface.contentItem;
    root.waitFor(() => Settings.isLoaded && [root.owner, root.first, root.second, root.ordinary].every(key => Service.canPresentPlugin(key) && root.main(key)), "settings and plugin startup").then(() => root.disableIpc(root.ordinary)).then(reply => {
      root.check(reply === "disabled: " + root.ordinary && !Registry.isPluginEnabled(root.ordinary) && !root.main(root.ordinary), "ordinary disable IPC reply changed: " + reply);
      root.pass("ordinary-ipc");
      // Do not wait for the new callback here: the unmodified shell must reach
      // the actual owner-disable assertion, not time out on a missing callback.
      root.check(root.setCopy(root.first) && root.setCopy(root.second), "could not arm owner targets");
      return root.waitFor(() => [root.first, root.second].every(key => Service.canPresentPlugin(key) && root.serves(key, "working")), "working targets");
    }).then(() => {
      root.monitorDisable = true;
      return root.disableIpc(root.owner);
    }).then(reply => {
      root.check(reply === "disabling (async): " + root.owner, "wrong owner IPC reply: " + reply);
      return root.waitFor(() => !root.main(root.owner), "owner disabled");
    }).then(() => {
      root.check(root.ownerDisables === 1 && !Registry.isPluginEnabled(root.owner) && root.serves(root.first, "installed") && root.serves(root.second, "installed"), "disable did not restore both installed targets");
      root.monitorDisable = false;
      return root.dataExists();
    }).then(() => {
      root.pass("owner-disable");
      root.check(Service.enablePlugin(root.owner, true), "could not re-enable owner");
      return root.waitFor(() => Service.canPresentPlugin(root.owner) && root.main(root.owner), "owner re-enabled");
    }).then(() => root.armCopies()).then(() => {
      const first = root.main(root.first);
      const second = root.main(root.second);
      return new Promise(resolve => Service.reloadPlugin(root.owner, resolve)).then(receipt => {
        root.check(receipt.status === "completed" && root.main(root.first) === first && root.main(root.second) === second && root.serves(root.first, "working") && root.serves(root.second, "working"), "owner reload disturbed a working copy");
      });
    }).then(() => {
      root.pass("owner-reload");
      return root.keepEditing();
    }).then(() => {
      root.pass("keep-editing");
      return root.busyTarget();
    }).then(() => {
      root.pass("busy-target");
      return root.workingCopyReceipts();
    }).then(() => {
      root.pass("working-copy-receipts");
      root.monitorRemove = true;
      return root.uninstall();
    }).then(receipt => {
      root.check(receipt.ok && !receipt.error && !root.main(root.owner) && !Registry.isPluginDownloaded(root.owner) && root.serves(root.first, "installed") && root.serves(root.second, "installed"), "owner removal did not restore installed copies");
      root.check(["broken", "unchanged", "clear", "revert"].every(id => root.completions[id] === 1), "each replacement completes once");
      root.pass("owner-remove");
      Qt.exit(0);
    }).catch(error => root.fail(error.message));
  }
}
