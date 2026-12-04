import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Plugins

ShellRoot {
  id: root

  readonly property string owner: "inactive-owner"
  readonly property string link: "inactive-target"
  readonly property string foreign: "inactive-foreign"
  readonly property string phase: Quickshell.env("M9_PHASE")
  property var pending: []
  property var events: []
  property var receipts: ({})
  property bool ownerDisabled: false
  property bool removingOwner: false
  property int removalUnloads: 0

  SettingsBootstrap {}

  Window {
    id: window
    visible: true
    width: 300
    height: 200
  }

  FileView {
    id: savedReceipt
    blockLoading: true
    printErrors: false
  }

  Connections {
    target: Service

    function onPluginEnabled(key) {
      if (key === root.link)
        root.events.push("enabled");
    }
    function onPluginLoaded(key) {
      if (key === root.link)
        root.events.push("loaded:" + root.main(key)?.value);
    }
    function onPluginUnloaded(key) {
      if (key === root.link)
        root.events.push("unloaded");
      if (key === root.owner && root.removingOwner) {
        if (Registry.workingCopySelection(root.link) || !Registry.isPluginDownloaded(root.owner))
          root.fail("owner removal retired its runtime before releasing the dormant selection");
        savedReceipt.path = root.path("receipt.json");
        if (!savedReceipt.text().length)
          root.fail("owner receipt vanished before the owner runtime unloaded");
        ++root.removalUnloads;
      }
    }
    function onPluginDisabled(key) {
      if (key === root.link)
        root.events.push("disabled");
      if (key === root.owner && root.phase === "restore") {
        if (Registry.workingCopySelection(root.link))
          root.fail("owner disable preceded dormant release");
        root.ownerDisabled = true;
      }
    }
  }

  Timer {
    interval: 20
    running: true
    repeat: true
    onTriggered: {
      const jobs = root.pending;
      root.pending = [];
      for (const job of jobs) {
        if (job.test())
          job.resolve();
        else if (Date.now() >= job.until)
          job.reject(new Error("Timed out: " + job.label));
        else
          root.pending.push(job);
      }
    }
  }

  function check(ok, message) {
    if (!ok)
      throw new Error(message);
  }

  function fail(message) {
    console.error("INACTIVE_COPY_FAIL: " + message);
    Qt.exit(2);
  }

  function pass(label) {
    console.log("INACTIVE_COPY_PASS: " + label);
  }

  function until(test, label) {
    return new Promise((resolve, reject) => root.pending.push({
                                                                test,
                                                                label,
                                                                resolve,
                                                                reject,
                                                                until: Date.now() + 5000
                                                              }));
  }

  function main(key) {
    return Service.getPluginAPI(key)?.mainInstance;
  }

  function path(label) {
    return Registry.getPluginDataDir(root.owner) + "/" + label;
  }

  function selected(label) {
    const selection = Registry.workingCopySelection(root.link);
    return label ? selection?.dir === root.path(label) && selection.owner === root.owner : selection === null;
  }

  function request(id, dir, owner = root.owner) {
    const options = {
      requestId: id,
      ownerPluginId: owner
    };
    let accepted;
    const completion = new Promise(resolve => {
      function completed(receipt) {
        root.receipts[id] = (root.receipts[id] ?? 0) + 1;
        resolve(receipt);
      }
      accepted = dir === null ? Service.clearPluginWorkingCopy(root.link, completed, options) : Service.setPluginWorkingCopy(root.link, dir, owner, completed, options);
    });
    return completion.then(receipt => {
      root.check(receipt.requestId === id && receipt.pluginKey === root.link && accepted === receipt.ok, "mis-correlated receipt: " + id);
      return receipt;
    });
  }

  function checkReceipt(receipt, revision, error = null) {
    root.check(receipt.ok === !error && receipt.outcome === (error ? "refused" : "selected-not-loaded") && receipt.error === error, "wrong receipt: " + JSON.stringify(receipt));
    root.check(receipt.requestedRevisionId === revision && receipt.servingRevisionId === null && receipt.entries.length === 1 && receipt.entries[0].entryPoint === "main" && receipt.entries[0].relativeEntryFile === "Main.qml" && receipt.entries[0].phase === "none" && receipt.entries[0].status === "not-attempted" && receipt.entries[0].errors.length === 0, "dormant request did not identify an unattempted revision: "
               + JSON.stringify(receipt));
  }

  function dormant() {
    root.check(!Registry.isPluginEnabled(root.link) && !Service.isPluginLoaded(root.link) && !Service.getPluginAPI(root.link) && !Service._settingsOwners[root.link] && !Service._pluginLoads[root.link], "selection touched the runtime or settings owner");
    root.check(!root.events.length && Settings.data.bar.widgets.left.length === 0 && Settings.data.bar.widgets.center.length === 0 && Settings.data.bar.widgets.right.length === 0, "selection emitted a lifecycle event or changed placement");
  }

  function units() {
    const key = root.link;
    const ownerKey = root.owner;
    const revision = root.path("edited");
    const callback = () => {};
    root.check(Service._workingCopyOwnerAvailable(ownerKey) && !Service._workingCopyOwnerAvailable(key) && !Service._workingCopyOwnerAvailable("missing"), "owner availability");
    for (const kind of ["disable", "remove", "reload"]) {
      Service._pluginReplacements[ownerKey] = {
        kind
      };
      try {
        root.check(Service._workingCopyOwnerAvailable(ownerKey) === (kind === "reload"), "owner guard: " + kind);
      } finally {
        delete Service._pluginReplacements[ownerKey];
      }
    }
    root.check(Service._inactiveWorkingCopyError(key, revision, ownerKey, callback, false, null) === null, "admit installed owned revision");
    root.check(Service._inactiveWorkingCopyError("missing", revision, ownerKey, callback, false, null) === "plugin-working-copy-invalid", "target missing");
    root.check(Service._inactiveWorkingCopyError(key, revision, key, callback, false, null) === "plugin-owner-unavailable", "disabled owner");
    root.check(Service._inactiveWorkingCopyError(key, revision, "", callback, false, null) === "plugin-not-enabled", "owner required");
    root.check(Service._inactiveWorkingCopyError(key, "", ownerKey, callback, false, {
                                                   owner: root.foreign
                                                 }) === "plugin-working-copy-owner-mismatch", "foreign clear");
    root.check(Service._inactiveWorkingCopyError(key, "", ownerKey, callback, false, {
                                                   owner: ownerKey
                                                 }) === null, "owned clear");
    root.check(Service._inactiveWorkingCopyError(key, "", "", callback, true, null) === null && Service._inactiveWorkingCopyError(key, revision, "", null, false, null) === null, "internal and legacy admission");
    for (const busy of [Service._settingsOwners, Service._pluginLoads]) {
      busy[key] = {};
      try {
        root.check(Service._inactiveWorkingCopyError(key, revision, ownerKey, callback, false, null) === "plugin-not-enabled", "live consumer blocks admission");
      } finally {
        delete busy[key];
      }
    }
    const request = Service._workingCopyRequest(key, revision + "/", {
                                                  requestId: 17
                                                });
    const receipts = [];
    root.check(Service._completeWorkingCopy(result => receipts.push(result), null, request, "selected-not-loaded"), "successful completion");
    root.check(receipts.length === 1 && receipts[0].requestId === 17 && receipts[0].pluginKey === key, "unit receipt identity");
    root.checkReceipt(receipts[0], revision);
    return root.ownerRemovalUnit();
  }

  function ownerRemovalUnit() {
    return root.apply("unit-remove", "edited").then(() => {
      const operation = {
        kind: "remove"
      };
      root.check(Service.hasOwnedPluginWorkingCopies(root.owner), "dormant copy was not counted as owned");
      Service._pluginReplacements[root.owner] = operation;
      return new Promise(resolve => Service._releaseOwnedWorkingCopies(root.owner, operation, resolve));
    }).then(() => {
      delete Service._pluginReplacements[root.owner];
      root.check(root.selected(null) && !Service.hasOwnedPluginWorkingCopies(root.owner), "remove preparation did not release the owned selection");
      root.check(Registry.isPluginDownloaded(root.owner) && Registry.isPluginEnabled(root.owner), "release retired the owner itself");
      root.dormant();
    });
  }

  function refusals() {
    const installed = Registry.getInstalledPluginDir(root.link);
    return root.request("bad-manifest", root.path("invalid")).then(receipt => {
      root.checkReceipt(receipt, root.path("invalid"), "plugin-working-copy-invalid");
      return root.request("foreign-clear", null, root.foreign);
    }).then(receipt => {
      root.checkReceipt(receipt, installed, "plugin-working-copy-owner-mismatch");
      return root.request("absent-owner", null, "missing");
    }).then(receipt => {
      root.checkReceipt(receipt, installed, "plugin-owner-unavailable");
      Service._retiringPlugins[root.link] = true;
      try {
        return root.request("busy", root.path("update"));
      } finally {
        delete Service._retiringPlugins[root.link];
      }
    }).then(receipt => {
      root.checkReceipt(receipt, root.path("update"), "plugin-replacement-in-progress");
      root.check(root.selected("edited"), "refusal changed selected revision");
      root.dormant();
    });
  }

  function apply(id, label) {
    return root.request(id, root.path(label)).then(receipt => {
      root.checkReceipt(receipt, root.path(label));
      root.check(root.selected(label), "did not select " + label);
      root.dormant();
      return receipt;
    });
  }

  function enable(label) {
    root.check(Service.enablePlugin(root.link, false), "normal enable refused");
    return root.until(() => Service.canPresentPlugin(root.link) && root.main(root.link), "target serves on first enable").then(() => {
      const main = root.main(root.link);
      root.check(main.value === label && main.pluginApi.pluginDir === root.path(label) && root.events.join() === "enabled,loaded:" + label, "first enable did not load the selected bytes exactly once: " + root.events.join());
    });
  }

  function inactive() {
    return root.request("apply", root.path("edited")).then(receipt => {
      if (Quickshell.env("M9_EXPECT") === "red") {
        root.check(!receipt.ok && receipt.outcome === "refused" && receipt.error === "plugin-not-enabled" && root.selected(null), "baseline did not refuse the installed dormant selection as expected");
        root.dormant();
        console.log("INACTIVE_COPY_RED: owned apply refused while disabled");
        return;
      }
      root.checkReceipt(receipt, root.path("edited"));
      root.check(root.selected("edited"), "owned dormant selection missing");
      root.dormant();
      return root.refusals().then(() => root.apply("update", "update")).then(() => root.apply("revert", "revert")).then(() => root.request("clear", null)).then(clear => {
        root.checkReceipt(clear, Registry.getInstalledPluginDir(root.link));
        root.check(root.selected(null), "dormant clear kept selection");
        root.dormant();
        return root.apply("edit-again", "edited");
      }).then(() => root.enable("edited")).then(() => root.request("enabled", root.path("update"))).then(loaded => {
        root.check(loaded.ok && loaded.outcome === "loaded" && loaded.servingRevisionId === root.path("update") && loaded.entries.some(entry => entry.entryPoint === "main" && entry.status === "instantiated") && root.main(root.link)?.value === "update", "enabled Apply did not serve the replacement");
      });
    });
  }

  function restore() {
    // The fixture owner republishes its saved receipt; the shell does not persist it.
    savedReceipt.path = root.path("receipt.json");
    const recorded = JSON.parse(savedReceipt.text());
    savedReceipt.path = "";
    root.check(recorded.owner === root.owner && recorded.pluginKey === root.link, "saved receipt has the wrong owner or target");
    return root.request("restore", recorded.requestedRevisionId).then(receipt => {
      root.checkReceipt(receipt, recorded.requestedRevisionId);
      root.check(root.selected("edited"), "still-owned receipt did not restore the recorded revision");
      root.dormant();
      return new Promise(resolve => Service.reloadPlugin(root.owner, resolve));
    }).then(reload => {
      root.check(reload.status === "completed" && root.selected("edited"), "owner reload lost dormant selection");
      root.check(Service.disablePlugin(root.owner), "owner disable refused");
      return root.until(() => !Registry.isPluginEnabled(root.owner) && !root.main(root.owner), "owner disabled");
    }).then(() => {
      root.check(root.ownerDisabled && root.selected(null), "owner disable did not release selection");
      root.check(Service.enablePlugin(root.owner, true), "owner enable refused");
      return root.until(() => Service.canPresentPlugin(root.owner) && root.main(root.owner), "owner back");
    }).then(() => root.apply("before-remove", "edited")).then(() => {
      root.removingOwner = true;
      return new Promise(resolve => Service.uninstallPlugin(root.owner, (ok, error) => resolve({
                                                                                                 ok,
                                                                                                 error
                                                                                               })));
    }).then(receipt => {
      root.check(receipt.ok, "owner uninstall failed: " + receipt.error);
      root.check(root.removalUnloads === 1, "did not observe exactly one owner unload on removal: " + root.removalUnloads);
      root.check(root.selected(null) && !Registry.isPluginDownloaded(root.owner) && Registry.isPluginDownloaded(root.link), "owner uninstall did not release the target or preserve its install");
      root.dormant();
    });
  }

  Component.onCompleted: {
    Service.pluginContainer = window.contentItem;
    root.until(() => Settings.isLoaded && root.main(root.owner) && root.main(root.foreign) && Registry.isPluginDownloaded(root.link), "installed target and owner ready").then(() => {
      root.dormant();
      root.check(root.selected(null), "cold profile already had a working selection");
      root.pass("ready");
      if (root.phase === "units")
        return root.units();
      if (root.phase === "record")
        return root.apply("record", "edited").then(receipt => console.log("INACTIVE_COPY_RECORD: " + JSON.stringify({
                                                                                                                      owner: root.owner,
                                                                                                                      pluginKey: receipt.pluginKey,
                                                                                                                      requestedRevisionId: receipt.requestedRevisionId
                                                                                                                    })));
      return root.phase === "restore" ? root.restore() : root.inactive();
    }).then(() => {
      root.check(Object.values(root.receipts).every(count => count === 1), "a request completed more than once");
      root.pass(root.phase);
      Qt.quit();
    }).catch(error => root.fail(error.message));
  }
}
