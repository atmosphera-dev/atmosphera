pragma Singleton

import QtQuick
import Quickshell
import "../../Helpers/BindingsDeployment.js" as BindingsDeployment
import "../../Helpers/BindingsStatus.js" as BindingsStatus
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import qs.Commons
import qs.Services.Compositor
import qs.Services.UI

// One FIFO owner. Request identity is not a supersession generation; every
// choice runs, and a failed head remains ahead of all subsequently queued work.
// Two things leave that order: a request whose caller withdraws it, and the start
// of the shell after it failed. It lets explicit choices pass, and one that
// succeeds has done all of its work.
Singleton {
  id: root

  property string _state: "WaitingStartup"
  property string _error: ""
  property string _phase: ""
  property int _serial: 0
  property int _revision: 0
  property var _queue: []
  property var _records: ({})
  property var _startupRunner: null
  property string _startupId: ""
  property var _startupObservers: []
  property bool _initialized: false
  property bool _notifying: false
  property var _deferredStart: null
  // A withdrawn request whose current step has not ended yet
  property var _leaving: null
  // Whose style was given to the settings last, null while that isn't known
  property var _lastStored: null
  // What goes on when the settings have answered whether they saved a style
  property var _storeWaiters: []
  // The style that is in use, "" while that isn't known
  property string _applied: ""

  readonly property string state: root._state
  readonly property bool isApplying: root._state === "Running"
  readonly property string lastError: root._error
  readonly property string requestedEnvironment: {
    void root._revision;
    return root._newestChoice();
  }
  readonly property int queueCount: {
    void root._revision;
    return root._queue.length;
  }
  readonly property string headEnvironment: {
    void root._revision;
    return root._queue.length ? root._queue[0].environment : "";
  }
  readonly property string headRequestId: {
    void root._revision;
    return root._queue.length ? root._queue[0].id : "";
  }
  readonly property var status: {
    void root._revision;
    return {
      "state": root._state,
      "queueCount": root._queue.length,
      "waitingCount": Math.max(0, root._queue.length - 1),
      "choiceWaits": root._queue.some((record, index) => index > 0 && record.kind !== "startup"),
      "headRequestId": root.headRequestId,
      "headEnvironment": root.headEnvironment,
      "requestedEnvironment": root.requestedEnvironment,
      "stage": root._phase,
      "error": root._error,
      "applied": root._applied === root._storedChoice()
    };
  }

  signal requestFinished(string requestId, int attemptId, string environment, bool success, string error)
  signal stageChanged(string requestId, int attemptId, string stage, string environment)

  function _changed() {
    root._revision++;
    Settings.setBindingsUnresolved(root._queue.length > 0 || !root._initialized);
  }

  function _record(environment, callback, options, kind) {
    var id = "bindings-" + (++root._serial);
    var record = {
      "id": id,
      "serial": root._serial,
      "environment": String(environment),
      "kind": kind || "environment",
      "context": options && options.context ? String(options.context) : "",
      "work": options && options.work ? JSON.parse(JSON.stringify(options.work)) : null,
      "prepare": options && typeof options.prepare === "function" ? options.prepare : null,
      "captureToken": options && options.captureToken ? String(options.captureToken) : "",
      "resetPath": options && options.resetPath ? JSON.parse(JSON.stringify(options.resetPath)) : null,
      "setupReceipt": null,
      "settingsReceipt": null,
      "storing": false,
      "quiet": !!options?.quiet,
      "attemptId": 0,
      "status": "Waiting",
      "error": "",
      "stage": "",
      "saveId": id,
      "callback": callback,
      "attemptEnded": false,
      "handoff": ""
    };
    root._records[id] = record;
    return record;
  }

  function init(startupRunner, onComplete) {
    if (root._initialized)
      return;
    root._initialized = true;
    root._startupRunner = startupRunner;
    Settings.beginManagedBindings();
    var startup = root._record(root._storedChoice(), onComplete, null, "startup");
    root._startupId = startup.id;
    root._queue.unshift(startup);
    root._state = "Idle";
    root._changed();
    root._pump();
  }

  function observeStartup(complete) {
    var startup = root._records[root._startupId];
    if (!startup || (root._outstanding(startup) && startup.status !== "Stopped")) {
      root._startupObservers.push(complete);
      return;
    }
    root._notify(complete, startup.status !== "Stopped", startup.error, startup, startup.attemptId);
  }

  function requestEnvironment(environment, onComplete, options) {
    var record = root._record(environment, onComplete, options);
    var last = root._queue[root._queue.length - 1];
    if (last && root._failedStart(last)) {
      root._queue.splice(-1, 0, record);
      if (root._queue[0] === record) {
        root._advance();
        return record.id;
      }
    } else
      root._queue.push(record);
    root._changed();
    root._pump();
    return record.id;
  }

  // Takes back exactly this request, waiting, running or stopped. It never runs or
  // reports afterwards, also not when the step it is in still ends; the next request
  // waits for that. What it has saved stays saved. Returns whether there was one.
  function withdraw(identity) {
    var record = root._records[identity];
    if (!record || record.kind === "startup" || !root._outstanding(record))
      return false;
    var wasHead = root._queue[0] === record;
    if (record.status === "Running") {
      record.attemptEnded = true;
      root._leaving = record;
    }
    record.status = "Withdrawn";
    record.callback = null;
    root._queue = root._queue.filter(other => other !== record);
    Settings.withdrawManagedRequest(record.id);
    if (record.saveId !== record.id)
      Settings.withdrawManagedRequest(record.saveId);
    if (wasHead)
      root._advance();
    else
      root._changed();
    return true;
  }

  // Saves a style for the next start of the shell and applies nothing now.
  function storeChoice(environment, onComplete) {
    return root._store(root._record(environment, onComplete));
  }

  // Saves the style of a request that was given up in the same way, unless the settings
  // have it, or one that was chosen later.
  function keepChoice(identity, onComplete) {
    var given = root._records[identity];
    var last = root._lastStored;
    if (last?.storing && last.serial >= given.serial) {
      root._storeWaiters.push(() => root.keepChoice(identity, onComplete));
      return;
    }
    if (root._stillStored(given) || (last && last.serial > given.serial)) {
      root._notify(onComplete, true, "", given, given.attemptId);
      return;
    }
    var record = root._record(given.environment, onComplete);
    record.serial = given.serial;
    root._store(record);
  }

  function _store(record) {
    record.status = "Storing";
    root._storeStarted(record);
    Settings.saveBindingsEnvironment(record.environment, function (result) {
      var saved = result.status === "saved" || result.status === "nothing_to_save";
      record.status = saved ? "Stored" : "Failed";
      if (saved) {
        Settings.releaseManagedRequest(record.id);
      } else {
        Logger.e("Bindings", "The style for the next start was not saved:", record.environment, result.error?.code);
        Settings.withdrawManagedRequest(record.id);
      }
      root._storeEnded(record, saved);
      root._changed();
      root._notify(record.callback, saved, saved ? "" : result.error?.code || "Managed bindings save failed", record, 0);
    }, record.id);
    return record.id;
  }

  // Whether the style that this request has saved is still the stored one
  function _stillStored(record) {
    return !!record.settingsReceipt && root._lastStored === record && record.environment === root._storedChoice();
  }

  function _storeStarted(record) {
    record.storing = true;
    root._lastStored = record;
  }

  function _storeEnded(record, saved) {
    record.storing = false;
    if (!saved && root._lastStored === record)
      root._lastStored = null;
    var waiters = root._storeWaiters;
    root._storeWaiters = [];
    for (var goOn of waiters)
      goOn();
  }

  function _outstanding(record) {
    return ["Waiting", "Running", "Stopped"].includes(record.status);
  }

  function _failedStart(record) {
    return record.kind === "startup" && record.status === "Stopped";
  }

  // The last request that somebody made, if there is one
  function _newestRequest() {
    return root._queue.filter(record => record.kind !== "startup").pop() ?? null;
  }

  function _newestChoice() {
    return root._newestRequest()?.environment ?? root._storedChoice();
  }

  function _storedChoice() {
    return Settings.data.bindings.environment || "none";
  }

  // Goes on with the head of the queue, after another one has left it. One that had
  // stopped stays stopped.
  function _advance() {
    if (root._initialized && !root._leaving) {
      var head = root._queue[0];
      var stopped = !!head && head.status === "Stopped";
      root._error = stopped ? head.error : "";
      root._phase = stopped ? head.stage : "";
      root._state = stopped ? "Stopped" : "Idle";
    }
    root._changed();
    root._pump();
  }

  // Whether this attempt goes on. If its request was withdrawn, the step that has
  // ended now was its last one.
  function _goesOn(record, attempt) {
    if (root._current(record, attempt))
      return true;
    if (root._leaving === record && record.attemptId === attempt) {
      root._leaving = null;
      root._advance();
    }
    return false;
  }

  function applyCurrentEnvironment(onComplete) {
    return root.requestEnvironment(root._storedChoice(), onComplete);
  }

  function requestStatus(identity) {
    void root._revision;
    var record = root._records[identity];
    return record ? {
                      "id": record.id,
                      "environment": record.environment,
                      "context": record.context,
                      "work": record.work ? JSON.parse(JSON.stringify(record.work)) : null,
                      "status": record.status,
                      "outstanding": root._outstanding(record),
                      "setupSaved": !!record.setupReceipt,
                      "attemptId": record.attemptId,
                      "error": record.error,
                      "handoff": record.handoff
                    } : null;
  }

  function latestRequestForContext(context) {
    var identity = "";
    for (var id in root._records) {
      if (root._records[id].context === context)
        identity = id;
    }
    return identity;
  }

  function reasonText(stage, error) {
    const key = BindingsStatus.reason(stage, error);
    return key ? I18n.tr(key) : error;
  }

  function _notify(callback, success, error, record, attempt) {
    if (typeof callback !== "function")
      return;
    try {
      callback(success, error, record.id, attempt);
    } catch (exception) {
      Logger.e("Bindings", "Completion callback failed for request", record.id);
    }
  }

  // Applies what has failed once more, or a stored style that isn't in use.
  function tryAgain() {
    if (root._state === "Stopped")
      root.retryHead();
    else
      root.applyCurrentEnvironment();
  }

  function retryHead(onComplete) {
    if (root._state !== "Stopped" || root._queue.length === 0) {
      if (typeof onComplete === "function") {
        try {
          onComplete(false, "No stopped head is available for Retry", "", 0);
        } catch (exception) {
          Logger.e("Bindings", "Rejected Retry callback failed");
        }
      }
      return "";
    }
    var record = root._queue[0];
    record.callback = onComplete;
    record.status = "Waiting";
    record.error = "";
    root._error = "";
    root._state = "Idle";
    root._changed();
    root._pump();
    return record.id;
  }

  function _pump() {
    if (!root._initialized || root._notifying || root._state !== "Idle" || root._queue.length === 0)
      return;
    var record = root._queue[0];
    record.attemptId++;
    record.attemptEnded = false;
    record.status = "Running";
    root._state = "Running";
    root._changed();
    var attempt = record.attemptId;
    if (record.kind === "startup") {
      // A later choice can have been saved since this request was made.
      record.environment = root._storedChoice();
      root._stage(record, attempt, "startup");
      try {
        if (typeof root._startupRunner !== "function") {
          root._settle(record, attempt, false, "Startup owner unavailable");
          return;
        }
        root._startupRunner(record.environment, function (success, error) {
          root._settle(record, attempt, success, error || "");
        });
      } catch (exception) {
        root._settle(record, attempt, false, "Startup operation failed");
      }
      return;
    }
    if (record.environment !== "macos" && record.environment !== "none") {
      root._settle(record, attempt, false, "Unsupported bindings environment");
      return;
    }
    if (record.prepare && !record.setupReceipt) {
      root._stage(record, attempt, "setup-save");
      if (!root._goesOn(record, attempt))
        return;
      var prepared = false;
      try {
        record.prepare(record.work, function (result) {
          if (prepared)
            return;
          prepared = true;
          if (!root._goesOn(record, attempt))
            return;
          if (result.status === "saved" || result.status === "nothing_to_save") {
            record.setupReceipt = result;
            root._save(record, attempt);
          } else
            root._settle(record, attempt, false, result.error?.code || "Captured setup save failed");
        }, record.id);
      } catch (exception) {
        root._settle(record, attempt, false, "Captured setup preparation failed");
      }
    } else {
      root._save(record, attempt);
    }
  }

  function _current(record, attempt) {
    return root._state === "Running" && root._queue[0] === record && record.attemptId === attempt && !record.attemptEnded;
  }

  function _stage(record, attempt, phase) {
    record.stage = phase;
    root._phase = phase;
    root._changed();
    root.stageChanged(record.id, attempt, phase, record.environment);
  }

  function _save(record, attempt) {
    if (!root._goesOn(record, attempt))
      return;
    root._stage(record, attempt, "save");
    if (!root._goesOn(record, attempt))
      return;
    // Persistence already succeeded on an earlier deployment attempt. Retry
    // continues that exact receipt, not a second save of a succeeded capture.
    if (root._stillStored(record)) {
      root._deploy(record, attempt);
      return;
    }
    if (record.settingsReceipt) {
      // Another style was stored since, so this one needs a capture of its own again.
      record.settingsReceipt = null;
      Settings.releaseManagedRequest(record.saveId);
      record.saveId = record.id + "/" + attempt;
    }
    root._storeStarted(record);
    try {
      Settings.saveBindingsEnvironment(record.environment, function (result) {
        var saved = result.status === "saved" || result.status === "nothing_to_save";
        if (saved)
          record.settingsReceipt = result;
        root._storeEnded(record, saved);
        if (!root._goesOn(record, attempt))
          return;
        if (saved)
          root._deploy(record, attempt);
        else
          root._settle(record, attempt, false, result.error?.code || "Managed bindings save failed");
      }, record.saveId, record.captureToken, record.resetPath, function (environment) {
        if (!root._current(record, attempt))
          return;
        // A reset's inherited environment is known only after the native
        // capture is admitted, not when the reset is appended to the FIFO.
        record.environment = String(environment);
        root._changed();
      });
    } catch (exception) {
      root._storeEnded(record, false);
      root._settle(record, attempt, false, "Managed bindings save failed");
    }
  }

  function _deploy(record, attempt) {
    root._stage(record, attempt, "deploy");
    if (!root._goesOn(record, attempt))
      return;
    root._applied = "";
    try {
      OwnedProcess.run(root, ["env", "ATMOSPHERA_SETTINGS_FILE=" + Settings.settingsFile, "ATMOSPHERA_SHELL_DIR=" + Quickshell.shellDir, Quickshell.shellDir + "/Scripts/bash/atmosphera", "bindings", "apply", "--environment", record.environment], null, function (result) {
        if (!root._goesOn(record, attempt))
          return;
        if (!result.success) {
          root._settle(record, attempt, false, BindingsDeployment.problem(result));
          return;
        }
        const zedProblem = BindingsDeployment.zedKeymapProblem(result.stderr);
        if (zedProblem) {
          Logger.w("Bindings", "Zed keymap left unchanged:", zedProblem);
          ToastService.showWarning(I18n.tr("toast.bindings.zed-unchanged"), zedProblem);
        }
        root._stage(record, attempt, "generate-handoff");
        if (!root._goesOn(record, attempt))
          return;
        try {
          NiriSessionInit.regenerate(record.environment, function (success, error, applicable) {
            if (!root._goesOn(record, attempt))
              return;
            // The deployed environment may add or remove an owned niri file that
            // input-method binds must not collide with; regenerate after it lands.
            if (success)
              InputMethodBinds.regenerate();
            record.handoff = success ? (applicable === false ? "NotApplicable" : "Accepted") : "Unknown";
            root._settle(record, attempt, success, error || "");
          });
        } catch (exception) {
          root._settle(record, attempt, false, "Session generation/handoff failed");
        }
      });
    } catch (exception) {
      root._settle(record, attempt, false, "Deployment child failed");
    }
  }

  function _settle(record, attempt, success, error) {
    if (!root._goesOn(record, attempt))
      return;
    var terminal = {
      "id": record.id,
      "attemptId": attempt,
      "environment": record.environment,
      "success": success === true,
      "error": success ? "" : (error || "Bindings request failed")
    };
    // Property/status listeners can explicitly Retry before requestFinished.
    // Guard pumping before any observable settlement and detach the old tuple.
    root._notifying = true;
    try {
      record.attemptEnded = true;
      var callback = record.callback;
      record.callback = null;
      var startupCallbacks = record.kind === "startup" ? root._startupObservers.slice() : [];
      if (record.kind === "startup")
        root._startupObservers = [];
      record.error = terminal.error;
      record.status = success ? "Succeeded" : "Stopped";
      if (success) {
        root._queue.shift();
        root._applied = record.environment;
        if (record.kind !== "startup") {
          Settings.releaseManagedRequest(record.id);
          Settings.releaseManagedRequest(record.saveId);
          root._replaceFailedStart();
        }
        root._state = "Idle";
        root._error = "";
        if (record.kind !== "startup") {
          Logger.i("Bindings", record.handoff === "Accepted" ? "Saved/deployed; niri accepted handoff:" : "Saved/deployed; niri handoff not applicable:", record.id, record.environment);
        }
      } else if (record.kind === "startup" && root._queue.length > 1) {
        root._queue.push(root._queue.shift());
        root._state = "Idle";
      } else {
        root._error = terminal.error;
        root._state = "Stopped";
      }
      if (!success) {
        Logger.e("Bindings", "Queue stopped at request", terminal.id, terminal.error);
        if (!record.quiet)
          ToastService.showError(I18n.tr(BindingsStatus.message({
                                                                  "state": "Stopped",
                                                                  "stage": record.stage
                                                                })), root.reasonText(record.stage, terminal.error));
      }
      root._phase = success ? "" : root._phase;
      root._changed();
      root.requestFinished(terminal.id, terminal.attemptId, terminal.environment, terminal.success, terminal.error);
      if (record.status !== "Withdrawn")
        root._notify(callback, terminal.success, terminal.error, terminal, terminal.attemptId);
      for (var si = 0; si < startupCallbacks.length; si++)
        root._notify(startupCallbacks[si], terminal.success, terminal.error, terminal, terminal.attemptId);
    } finally {
      root._notifying = false;
    }
    root._pump(); // Stopped is never advanced by this path.
  }

  // An explicit choice was applied, which is all that a failed start left undone.
  function _replaceFailedStart() {
    for (var start of root._queue.filter(root._failedStart)) {
      start.status = "Replaced";
      start.error = "";
    }
    root._queue = root._queue.filter(root._outstanding);
  }

  Connections {
    target: Settings
    function onBindingsEnvironmentRequested(environment, captureToken) {
      root.requestEnvironment(environment, null, {
                                captureToken: captureToken
                              });
    }
    function onBindingsResetRequested(path) {
      root.requestEnvironment(Settings.data.bindings.environment, null, {
                                resetPath: path
                              });
    }
  }
}
