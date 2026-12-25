pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import "../../Helpers" as Helpers
import qs.Commons
import qs.Services.Keyboard

Singleton {
  id: root

  readonly property var entries: root.mergeEntries(root._discovered, Settings.data.compositor.niri.enabledSnippets, root._pendingId, Object.assign(Object.create(null), NiriSessionInit.skippedSnippets, root._errors))
  readonly property bool busy: root._pendingId !== ""
  readonly property string userDirectory: NiriSessionInit.xdgConfigHome + "/atmosphera/niri.d"

  property bool _active: false
  property bool _listing: false
  property bool _refreshQueued: false
  property var _discovered: []
  property string _pendingId: ""
  property var _errors: Object.create(null)

  function init() {
    if (root._active || !NiriIpcStatus.isNiriSession)
      return;
    root._active = true;
    root.refresh();
  }

  function mergeEntries(discovered, enabled, pendingId, errors) {
    return discovered.map(function (entry) {
      return Object.assign({}, entry, {
                             "enabled": enabled.includes(entry.id),
                             "pending": pendingId === entry.id,
                             "error": errors[entry.id] || ""
                           });
    });
  }

  function nextEnabledSnippets(currentList, snippetId, enabled) {
    const next = new Set(currentList);
    if (enabled)
      next.add(snippetId);
    else
      next.delete(snippetId);
    return Array.from(next).sort();
  }

  function refresh() {
    if (!root._active)
      return;
    if (root._listing) {
      root._refreshQueued = true;
      return;
    }
    root._listing = true;
    listRetry.stop();
    const command = ["python3", "-B", Quickshell.shellDir + "/Scripts/python/src/niri/snippets.py", "--list"];
    OwnedProcess.run(root, command, null, root._listingFinished);
  }

  function _listingFinished(result) {
    if (!root._active)
      return;
    try {
      if (!result.success)
        throw new Error(result.stderr.trim() || result.error);
      root._discovered = JSON.parse(result.stdout);
      listRetry.reset();
    } catch (error) {
      Logger.w("NiriSnippets", "Could not discover snippets: " + error);
      listRetry.schedule(60000);
    }
    root._listing = false;
    if (root._refreshQueued) {
      root._refreshQueued = false;
      root.refresh();
    }
  }

  function _watchEvent(line) {
    if (!root._active)
      return;
    try {
      const event = JSON.parse(line).event;
      if (event === "ready" || event === "changed") {
        watcher.confirmWorking();
        root.refresh();
      }
    } catch (error) {
      Logger.w("NiriSnippets", "Invalid snippet watcher event: " + error);
    }
  }

  function _recordError(snippetId, error) {
    const errors = Object.assign(Object.create(null), root._errors);
    if (error)
      errors[snippetId] = error;
    else
      delete errors[snippetId];
    root._errors = errors;
  }

  function setSnippetEnabled(snippetId, enabled, callback) {
    const complete = typeof callback === "function" ? callback : function (success, error) {};
    if (!root._active || root.busy || !root._discovered.some(entry => entry.id === snippetId)) {
      complete(false, "Niri snippet is unavailable or busy");
      return;
    }
    const current = Settings.data.compositor.niri.enabledSnippets;
    if (current.includes(snippetId) === enabled) {
      complete(true, "");
      return;
    }
    root._apply(snippetId, root.nextEnabledSnippets(current, snippetId, enabled), enabled ? snippetId : "", complete);
  }

  function _apply(requestId, candidate, requiredSnippet, complete) {
    const editor = Settings.createEditor("compositor.niri.enabledSnippets");
    if (!editor) {
      const error = "Could not open the saved niri snippet selection";
      root._recordError(requestId, error);
      complete(false, error);
      return;
    }
    root._recordError(requestId, "");
    root._pendingId = requestId;
    NiriSessionInit.applySnippets(candidate, requiredSnippet, function (settle) {
      editor.apply(candidate, function (result) {
        const durable = result?.status === "saved" || result?.status === "nothing_to_save";
        settle(durable ? "" : "Could not save the niri snippet selection: " + (result?.error?.code || "settings save failed"));
      });
    }, function (success, error) {
      editor.discard();
      if (success)
        InputMethodBinds.regenerate();
      root._recordError(requestId, error);
      root._pendingId = "";
      complete(success, error);
    });
  }

  function reset(complete) {
    if (!root._active || root.busy) {
      complete(false, "Niri snippets are unavailable or busy");
      return;
    }
    root._apply(".reset", [], "", complete);
  }

  Helpers.WatchProcess {
    id: watcher
    wanted: root._active
    command: ["python3", "-Bu", Quickshell.shellDir + "/Scripts/python/src/niri/watch-snippets.py"]
    stdout: SplitParser {
      onRead: line => root._watchEvent(line)
    }
    stderr: SplitParser {
      onRead: line => Logger.w("NiriSnippets", line)
    }
  }

  Helpers.RetryTimer {
    id: listRetry
    onTriggered: root.refresh()
  }

  Component.onDestruction: root._active = false
}
