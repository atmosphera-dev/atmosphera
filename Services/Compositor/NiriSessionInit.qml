pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import qs.Commons
import qs.Services.Compositor

Singleton {
  id: root
  readonly property string xdgConfigHome: Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config"
  readonly property string niriDir: root.xdgConfigHome + "/niri"
  readonly property string sessionConfig: root.niriDir + "/atmosphera-session.kdl"
  readonly property string baselineSource: Quickshell.shellDir + "/Configs/niri/atmosphera.kdl"
  readonly property string activeConfig: root._activeConfig
  readonly property var skippedSnippets: root._skippedSnippets
  // A new generation can use exactly the same path as the previous one.
  signal configAccepted
  property string _activeConfig: ""
  property var _skippedSnippets: ({})
  property bool _busy: false
  property var _pendingLoader: null
  readonly property var _bridge: ipcLoader.status === Loader.Ready ? ipcLoader.item : null

  function init(environment, complete) {
    root.regenerate(environment, complete);
  }

  function regenerate(environment, complete) {
    root._regenerate(environment, root._savedSnippets(), complete);
  }

  function _savedSnippets() {
    return Settings.data.compositor?.niri?.enabledSnippets ?? [];
  }

  function applySnippets(snippets, requiredSnippet, persist, complete) {
    const environment = String(Settings.data.bindings.environment || "none");
    root._regenerate(environment, snippets, function (success, error, applicable) {
      complete(applicable && success, applicable ? error : "Niri session is unavailable");
    }, requiredSnippet, persist);
  }

  function _regenerate(environment, snippets, complete, requiredSnippet, afterAccepted) {
    if (!NiriIpcStatus.isNiriSession) {
      if (typeof complete === "function")
        complete(true, "", false);
      return;
    }
    if (root._busy) {
      if (typeof complete === "function")
        complete(false, "Concurrent niri generation rejected", true);
      return;
    }
    root._busy = true;
    root._generate(environment, snippets, false, function (success, error) {
      root._busy = false;
      if (typeof complete === "function")
        complete(success, error, true);
    }, requiredSnippet, afterAccepted);
  }

  // Hold the generation slot across the file operation and any rollback.
  // A concurrent bindings request must not republish the include mid-retirement
  // or prevent us from restoring it on failure.
  function retireI18n(environment, remove, complete) {
    if (!NiriIpcStatus.isNiriSession || root._busy) {
      complete("Niri session is unavailable or busy; legacy i18n file left in place");
      return;
    }
    root._busy = true;
    // complete(error, unapplied): the removal's outcome, then whether niri still
    // has to be brought in line with it.
    function finish(error, unapplied) {
      root._busy = false;
      complete(error, unapplied || "");
    }
    let removing = false;
    root._generate(environment, root._savedSnippets(), true, function (success, error) {
      if (success)
        finish("", error);
      else
        finish(removing ? error : "session without the legacy include was not applied: " + error);
    }, "", function (settle) {
      removing = true;
      remove(settle);
    });
  }

  function _generate(environment, snippets, excludeI18n, complete, requiredSnippet, afterAccepted, recover) {
    var terminal = false;
    let worker = null;
    let accepted = false;
    let committed = false;
    let activating = false;
    let awaitingCaller = false;
    let workerLost = "";
    let publication = null;
    let restored = false;
    let problem = "";
    let notApplied = "";
    let skipped = {};
    function finish(success, error) {
      if (terminal)
        return;
      terminal = true;
      root._pendingLoader = null;
      if (success) {
        root._activeConfig = root.sessionConfig;
        root._skippedSnippets = skipped;
        root.configAccepted();
      }
      complete(success, error || "");
    }
    function settle(error) {
      if (terminal)
        return;
      awaitingCaller = false;
      if (workerLost) {
        republishSaved(error || "");
        return;
      }
      problem = error || "";
      committed = !problem;
      worker.write(committed ? "commit\n" : "rollback\n");
    }
    function workerExited(error) {
      const failure = problem || error;
      // Without the caller's answer the worker keeps a wrapper that omits the
      // legacy layer. Unless a removal decides about that, it has to come back.
      if (awaitingCaller || (activating && excludeI18n))
        workerLost = failure || "The niri configuration worker ended early";
      else if (failure && committed && typeof afterAccepted === "function")
        republishSaved("");
      else if (failure && excludeI18n && publication && !restored)
        republishSaved(failure);
      else
        finish(committed && !failure, failure || notApplied);
    }
    // The worker ended without hearing the caller's outcome, so its files are not
    // what the caller settled on. That outcome stands: an empty error is a success
    // even when niri cannot be brought in line with it now. Files that changed
    // since the lost publication are kept.
    function republishSaved(error) {
      terminal = true;
      root._generate(environment, root._savedSnippets(), false, function (success, failure) {
        const unapplied = success ? "" : "The saved niri config is not applied yet: " + failure;
        complete(!error, [error, unapplied].filter(text => text !== "").join("; "));
      }, "", null, publication);
    }
    function restoreActivatedConfig(report) {
      if (!accepted || !report.hasWrapper) {
        worker.write("done\n");
        return;
      }
      root._bridge.activate(root.sessionConfig, function (reactivated, error) {
        if (terminal)
          return;
        if (!reactivated)
          problem += "; could not reactivate the prior config: " + error;
        worker.write("done\n");
      });
    }
    function receive(line) {
      const report = JSON.parse(line);
      if (report.event === "error") {
        problem = problem ? problem + "; " + report.message : report.message;
      } else if (report.event === "preserved") {
        Logger.w("NiriSessionInit", report.message);
      } else if (report.event === "unapplied") {
        notApplied = report.message;
      } else if (report.event === "restored") {
        restored = true;
        restoreActivatedConfig(report);
      } else if (report.event === "published") {
        skipped = report.skipped;
        publication = report.publication;
        activating = true;
        root._bridge.activate(root.sessionConfig, function (success, error) {
          if (terminal)
            return;
          activating = false;
          accepted = success;
          if (workerLost)
            republishSaved(workerLost);
          else if (!success)
            settle(error || "Niri refused the configuration handoff");
          else if (typeof afterAccepted === "function") {
            awaitingCaller = true;
            afterAccepted(settle);
          } else
            settle("");
        });
      }
    }
    function start() {
      root._pendingLoader = null;
      if (!root._bridge || !root._bridge.stateApiAvailable) {
        NiriIpcStatus.reportUnavailable();
        finish(false, "niriqml 0.3.0 or newer required for configuration handoff");
        return;
      }
      try {
        const peer = root._bridge.peerPid > 0 ? String(root._bridge.peerPid) : "-1";
        const command = ["python3", "-B", Quickshell.shellDir + "/Scripts/python/src/niri/session-config.py", "--directory", root.niriDir, "--baseline", root.baselineSource, "--peer-pid", peer, "--environment", environment, "--handoff", "--skip-invalid-snippets"];
        for (const snippet of snippets)
          command.push("--enabled-snippet=" + snippet);
        for (const snippet of root._savedSnippets())
          command.push("--saved-snippet=" + snippet);
        if (requiredSnippet)
          command.push("--required-snippet=" + requiredSnippet);
        if (excludeI18n)
          command.push("--exclude-i18n");
        if (recover)
          command.push("--recover=" + JSON.stringify(recover));
        worker = OwnedProcess.open(root, command, receive, workerExited);
      } catch (error) {
        finish(false, "Session preparation failed: " + error);
      }
    }
    ipcLoader.active = true;
    if (ipcLoader.status === Loader.Ready || ipcLoader.status === Loader.Error)
      start();
    else
      root._pendingLoader = start;
  }

  Loader {
    id: ipcLoader
    active: false
    source: "NiriSessionIpc.qml"
    onStatusChanged: {
      if (root._pendingLoader && (status === Loader.Ready || status === Loader.Error)) {
        const ready = root._pendingLoader;
        root._pendingLoader = null;
        ready();
      }
    }
  }
}
