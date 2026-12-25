pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import qs.Commons
import qs.Services.UI

// Clipboard history service using cliphist + local content cache
Singleton {
  id: root

  // Public API
  property bool active: Settings.data.appLauncher.enableClipboardHistory && cliphistAvailable
  property bool loading: false
  property var items: [] // [{id, preview, mime, isImage}]

  // Check if cliphist is available on the system
  property bool cliphistAvailable: false
  property bool dependencyChecked: false

  // Optional automatic watchers to feed cliphist DB
  property bool autoWatch: true
  property bool watchersStarted: false
  property int _pendingListWidth: 0
  property int _listRevision: 0 // revision when the running list started

  // Decoded thumbnails by id. imageDecoded(id) announces each one, so a
  // decode only touches the rows of that item.
  property var imageDataById: ({})
  property var _imageDataInsertOrder: [] // insertion-order IDs for LRU eviction
  readonly property int _imageDataMaxEntries: 20 // max decoded images held in RAM at once
  property int revision: 0

  // Full text by history id, only ever read from that history entry
  property var contentCache: ({})

  // Approximate first-seen timestamps for entries this session (seconds)
  property var firstSeenById: ({})

  // Running text decodes: {id: {cbs}}, one job per id
  property var _textDecodes: ({})

  // Queue for base64 decodes
  property var _b64Queue: [] // [{id, mime, cbs}], at most one job per id
  property var _b64CurrentCbs: []
  property string _b64CurrentMime: ""
  property string _b64CurrentId: ""

  signal listCompleted
  signal imageDecoded(string id)

  // Check if cliphist is available
  Component.onCompleted: {
    checkCliphistAvailability();
  }

  // Check dependency availability
  function checkCliphistAvailability() {
    if (dependencyChecked)
      return;
    dependencyCheckProcess.command = ["sh", "-c", "command -v cliphist"];
    dependencyCheckProcess.running = true;
  }

  // Process to check if cliphist is available
  Process {
    id: dependencyCheckProcess
    stdout: StdioCollector {}
    onExited: exitCode => {
      root.dependencyChecked = true;
      if (exitCode === 0) {
        root.cliphistAvailable = true;
        // Start watchers if feature is enabled
        if (root.active) {
          startWatchers();
        }
      } else {
        root.cliphistAvailable = false;
        // Show toast notification if feature is enabled but cliphist is missing
        if (Settings.data.appLauncher.enableClipboardHistory) {
          ToastService.showWarning(I18n.tr("toast.clipboard.unavailable"), I18n.tr("toast.clipboard.unavailable-desc"), 6000);
        }
      }
    }
  }

  // Start/stop watchers when enabled changes
  onActiveChanged: {
    if (root.active) {
      startWatchers();
      watchDatabase.running = true;
      list();
    } else {
      stopWatchers();
      databaseDebounce.stop();
      databaseRetry.stop();
      watchDatabase.running = false;
      _pendingListWidth = 0;
      listProc.running = false;
      loading = false;
      items = [];
      revision++;
      retireHistory();
    }
  }

  Process {
    id: watchDatabase
    command: ["python3", "-B", Quickshell.shellDir + "/Scripts/python/src/clipboard/watch-cliphist.py"]
    stdinEnabled: true
    stdout: SplitParser {
      onRead: line => root.onDatabaseEvent(line)
    }
    stderr: SplitParser {
      onRead: line => Logger.w("Clipboard", line)
    }
    onExited: {
      if (root.active)
        databaseRetry.restart();
    }
  }

  function onDatabaseEvent(line): void {
    if (active && line === "changed")
      databaseDebounce.restart();
  }

  Timer {
    id: databaseDebounce
    interval: 150
    onTriggered: root.list()
  }

  Timer {
    id: databaseRetry
    interval: 1000
    onTriggered: if (root.active)
                   watchDatabase.running = true
  }

  // Internal process objects
  Process {
    id: listProc
    stdout: StdioCollector {}
    onExited: exitCode => {
      if (!root.active)
        return;
      // Entries were deleted, wiped or disabled since this list started.
      if (root._listRevision !== root.revision) {
        Qt.callLater(root.list);
        return;
      }
      const out = String(stdout.text);
      const lines = out.split('\n').filter(l => l.length > 0);
      // cliphist list default format: "<id> <preview>" or "<id>\t<preview>"
      const parsed = lines.map((l, i) => {
        let id = "";
        let preview = "";
        const m = l.match(/^(\d+)\s+(.+)$/);
        if (m) {
          id = m[1];
          preview = m[2];
        } else {
          const tab = l.indexOf('\t');
          id = tab > -1 ? l.slice(0, tab) : l;
          preview = tab > -1 ? l.slice(tab + 1) : "";
        }
        const lower = preview.toLowerCase();
        const isImage = lower.startsWith("[image]") || lower.includes(" binary data ");
        // Best-effort mime guess from preview
        var mime = "text/plain";
        if (isImage) {
          if (lower.includes(" png"))
            mime = "image/png";
          else if (lower.includes(" jpg") || lower.includes(" jpeg"))
            mime = "image/jpeg";
          else if (lower.includes(" webp"))
            mime = "image/webp";
          else if (lower.includes(" gif"))
            mime = "image/gif";
          else
            mime = "image/*";
        }
        // Record first seen time for new ids (approximate copy time)
        if (!root.firstSeenById[id]) {
          const assumedAge = i * 15 * 60;
          root.firstSeenById[id] = Time.timestamp - assumedAge;
        }
        // Smart type detection
        var contentType = "text";
        if (isImage) {
          contentType = "image";
        } else {
          const t = preview.trim();
          const tLower = t.toLowerCase();
          if (/^#([a-f0-9]{3}|[a-f0-9]{6}|[a-f0-9]{8})$/.test(tLower)) {
            contentType = "color";
          } else if (/^https?:\/\//i.test(t)) {
            contentType = "link";
          } else if (/^(\/|~\/|file:\/\/)/i.test(t) && !t.startsWith('//') && !t.includes('\n')) {
            contentType = "file";
          } else if ((t.includes('{') && t.includes('}') && (t.includes(';') || t.includes('='))) || t.includes('</') || t.includes('/>') || t.includes('=>') || t.includes('===') || t.includes('!==') || t.includes('::') || t.includes('->') ||
                     /^(?:const|let|var|function|class|struct|interface|type|enum|import|export|func|fn|pub|def|using|namespace|property|public|private|protected)\b/i.test(t) || /^(?:#include|#define|#\[|@|\/\/|\/\*|<\?|<html|<body|<!DOCTYPE)/i.test(t) || /\b(?:require\(|module\.exports)\b/i.test(t)) {
            contentType = "code";
          }
        }

        return {
          "id": id,
          "preview": preview,
          "isImage": isImage,
          "mime": mime,
          "contentType": contentType
        };
      });

      // Filter out browser junk when copying images
      const filtered = parsed.filter(item => {
        if (item.isImage)
          return true;
        const p = item.preview;
        // Skip UTF-16 encoded text (has null bytes between chars), chromium browser artifact
        const nullCount = (p.match(/\x00/g) || []).length;
        if (nullCount > p.length * 0.2)
          return false;
        // Skip browser-generated HTML wrapper, firefox
        if (p.toLowerCase().startsWith("<meta http-equiv="))
          return false;
        return true;
      });

      items = filtered;
      loading = false;

      root.listCompleted();
      Qt.callLater(root.startPendingList);
    }
  }

  Process {
    id: copyProc
    stdout: StdioCollector {}
  }

  // The paste being copied and typed, or null
  property var _pasteJob: null
  readonly property bool pasting: _pasteJob !== null || copyProc.running

  Process {
    id: deleteProc
    property string entryId: ""
    stdout: StdioCollector {}
    onExited: exitCode => {
      root.retireEntry(entryId);
      revision++;
      Qt.callLater(() => list());
    }
  }

  Process {
    id: wipeProc
    command: ["cliphist", "wipe"]
    onExited: {
      root.retireHistory();
      root.revision++;
      root.list();
    }
  }

  // Base64 decode pipeline (queued)
  Process {
    id: decodeB64Proc
    stdout: StdioCollector {}
    onExited: exitCode => {
      const b64 = String(stdout.text).trim();
      root.finishImageDecode(exitCode === 0 ? b64 : "");
    }
  }

  function finishImageDecode(b64): void {
    const url = b64 ? `data:${root._b64CurrentMime};base64,${b64}` : "";
    const entryId = root._b64CurrentId;
    const callbacks = root._b64CurrentCbs;
    if (entryId !== "" && url) {
      root.imageDataById[entryId] = url;
      // Track insertion order (one slot per id) and evict the oldest beyond
      // the cap. Eviction drops only this cache; shown images stay loaded.
      const previous = root._imageDataInsertOrder.indexOf(entryId);
      if (previous !== -1)
        root._imageDataInsertOrder.splice(previous, 1);
      root._imageDataInsertOrder.push(entryId);
      while (root._imageDataInsertOrder.length > root._imageDataMaxEntries) {
        const evicted = root._imageDataInsertOrder.shift();
        delete root.imageDataById[evicted];
      }
    }
    root._b64CurrentCbs = [];
    root._b64CurrentMime = "";
    root._b64CurrentId = "";
    settleCallbacks(callbacks, url);
    if (entryId !== "" && url)
      root.imageDecoded(entryId);
    Qt.callLater(root._startNextB64);
  }

  // Text watcher - stores to cliphist and triggers content capture
  Process {
    id: watchText
    stdout: StdioCollector {}
    onExited: exitCode => {
      if (root.autoWatch && root.watchersStarted && Settings.data.appLauncher.clipboardWatchTextCommand.trim() !== "") {
        watchTextRestartTimer.restart();
      }
    }
  }

  Timer {
    id: watchTextRestartTimer
    interval: 1000
    repeat: false
    onTriggered: {
      if (root.autoWatch && root.watchersStarted)
        watchText.running = true;
    }
  }

  // Image watcher
  Process {
    id: watchImage
    stdout: StdioCollector {}
    onExited: exitCode => {
      if (root.autoWatch && root.watchersStarted && Settings.data.appLauncher.clipboardWatchImageCommand.trim() !== "") {
        watchImageRestartTimer.restart();
      }
    }
  }

  Timer {
    id: watchImageRestartTimer
    interval: 1000
    repeat: false
    onTriggered: {
      if (root.autoWatch && root.watchersStarted)
        watchImage.running = true;
    }
  }

  function startWatchers() {
    if (!root.active || !autoWatch || watchersStarted || !root.cliphistAvailable)
      return;
    watchersStarted = true;

    // Text watcher
    watchText.command = ["sh", "-c", Settings.data.appLauncher.clipboardWatchTextCommand];
    watchText.running = true;

    // Image watcher
    watchImage.command = ["sh", "-c", Settings.data.appLauncher.clipboardWatchImageCommand];
    watchImage.running = true;
  }

  function stopWatchers() {
    if (!watchersStarted)
      return;
    watchText.running = false;
    watchImage.running = false;
    watchersStarted = false;
  }

  function list(maxPreviewWidth) {
    if (!root.active || !root.cliphistAvailable)
      return;
    _pendingListWidth = maxPreviewWidth || _pendingListWidth || 100;
    startPendingList();
  }

  function startPendingList(): void {
    if (!active || listProc.running || !_pendingListWidth)
      return;
    loading = true;
    _listRevision = revision;
    listProc.command = ["cliphist", "list", "-preview-width", String(_pendingListWidth)];
    _pendingListWidth = 0;
    listProc.running = true;
  }

  // Get content for an ID - uses cache first, falls back to cliphist decode
  function getContent(id) {
    if (root.contentCache[id]) {
      return root.contentCache[id];
    }
    return null;
  }

  // Async decode - checks cache first, then falls back to cliphist
  function decode(id, cb) {
    if (!root.cliphistAvailable) {
      if (cb)
        cb("");
      return;
    }

    // Check cache first
    const cached = root.contentCache[id];
    if (cached) {
      if (cb)
        cb(cached);
      return;
    }

    const key = String(id);
    const running = root._textDecodes[key];
    if (running) {
      if (cb)
        running.cbs.push(cb);
      return;
    }
    const job = {
      "cbs": cb ? [cb] : []
    };
    root._textDecodes[key] = job;
    OwnedProcess.run(root, ["cliphist", "decode", key], null, function (result) {
      root.finishTextDecode(key, job, result.success ? result.stdout : "");
    });
  }

  function finishTextDecode(key, job, content): void {
    if (root._textDecodes[key] !== job)
      return;
    delete root._textDecodes[key];
    // Cache the result if successful
    if (content.trim())
      root.contentCache[key] = content;
    settleCallbacks(job.cbs, content);
  }

  // A caller may be gone by now; it must not cost the others their answer.
  function settleCallbacks(callbacks, value): void {
    for (const cb of callbacks) {
      try {
        cb(value);
      } catch (e) {}
    }
  }

  function decodeToDataUrl(id, mime, cb) {
    if (!root.cliphistAvailable) {
      if (cb)
        cb("");
      return;
    }
    // If cached, return immediately
    if (root.imageDataById[id]) {
      if (cb)
        cb(root.imageDataById[id]);
      return;
    }
    // One job per id: a request for an id already decoding or queued only
    // adds its callback. A single process handles jobs sequentially.
    const key = String(id);
    const pending = key === root._b64CurrentId ? root._b64CurrentCbs : (root._b64Queue.find(job => job.id === key) || {}).cbs;
    if (pending) {
      if (cb)
        pending.push(cb);
      return;
    }
    root._b64Queue.push({
                          "id": key,
                          "mime": mime || "image/*",
                          "cbs": cb ? [cb] : []
                        });
    _startNextB64();
  }

  function getImageData(id) {
    if (id === undefined) {
      return null;
    }
    return root.imageDataById[id];
  }

  function _startNextB64() {
    if (root._b64Queue.length === 0 || !root.cliphistAvailable || decodeB64Proc.running || root._b64CurrentId !== "")
      return;
    const job = root._b64Queue.shift();
    root._b64CurrentCbs = job.cbs;
    root._b64CurrentMime = job.mime;
    root._b64CurrentId = job.id;
    decodeB64Proc.command = ["sh", "-c", 'cliphist decode "$1" | base64 -w 0', "cliphist-decode", job.id];
    decodeB64Proc.running = true;
  }

  function copyToClipboard(id, mime) {
    if (!root.cliphistAvailable) {
      return;
    }
    copyProc.command = copyEntryCommand(id, mime);
    copyProc.running = true;
  }
  function copyText(text) {
    copyProc.command = ["wl-copy", "--", String(text)];
    copyProc.running = true;
  }

  function isImageMime(mime): bool {
    return !!mime && mime.startsWith("image/");
  }

  // The id and type are arguments of the pipeline, never part of its source.
  function copyEntryCommand(id, mime): var {
    return ["sh", "-c", 'cliphist decode "$1" | wl-copy ${2:+--type "$2"}', "clipboard-copy", String(id), isImageMime(mime) ? mime : ""];
  }

  // Both pastes copy first. admitted() is asked right before the keys are sent;
  // if it answers false the content only stays on the clipboard. settled() is
  // called once, however the paste ended.
  function pasteFromClipboard(id, mime, admitted, settled) {
    if (!root.cliphistAvailable) {
      if (settled)
        settled();
      return;
    }
    const keys = isImageMime(mime) ? ["wtype", "-M", "ctrl", "-k", "v"] : ["wtype", "-M", "ctrl", "-M", "shift", "v"];
    paste(copyEntryCommand(id, mime), null, keys, admitted, settled);
  }

  function pasteText(text, admitted, settled) {
    if (!text) {
      if (settled)
        settled();
      return;
    }
    paste(["wl-copy"], String(text), ["wtype", "-M", "ctrl", "-M", "shift", "v"], admitted, settled);
  }

  function paste(copyCommand, input, keys, admitted, settled): void {
    if (_pasteJob !== null) {
      if (settled)
        settled();
      return;
    }
    _pasteJob = {
      "settled": settled
    };
    OwnedProcess.run(root, copyCommand, input, function (copied) {
      if (!copied.success)
        root.finishPaste("Could not copy for pasting: " + copied.error);
      else if (admitted && !admitted())
        root.finishPaste("");
      else
        OwnedProcess.run(root, keys, null, typed => root.finishPaste(typed.success ? "" : "Could not type the paste keys: " + typed.error));
    });
  }

  function finishPaste(problem): void {
    const job = _pasteJob;
    if (problem)
      Logger.w("Clipboard", problem);
    _pasteJob = null;
    if (job.settled)
      job.settled();
  }

  function deleteById(id) {
    if (!root.cliphistAvailable) {
      return;
    }
    if (deleteProc.running) {
      return;
    }
    const idStr = String(id).trim();
    retireEntry(idStr);
    deleteProc.entryId = idStr;
    deleteProc.command = ["sh", "-c", `echo ${idStr} | cliphist delete`];
    deleteProc.running = true;
  }

  function wipeAll() {
    if (!root.cliphistAvailable) {
      return;
    }
    retireHistory();

    wipeProc.running = true;
  }

  // Forget one entry. Its running or queued decodes answer "" now, and what they
  // still produce is dropped: finishTextDecode and finishImageDecode only accept
  // the job that is current.
  function retireEntry(id): void {
    const key = String(id);
    delete root.contentCache[key];
    delete root.imageDataById[key];
    const orderIdx = root._imageDataInsertOrder.indexOf(key);
    if (orderIdx !== -1)
      root._imageDataInsertOrder.splice(orderIdx, 1);

    let callbacks = [];
    const textJob = root._textDecodes[key];
    if (textJob) {
      delete root._textDecodes[key];
      callbacks = callbacks.concat(textJob.cbs);
    }
    if (root._b64CurrentId === key) {
      callbacks = callbacks.concat(root._b64CurrentCbs);
      root._b64CurrentCbs = [];
      root._b64CurrentMime = "";
      root._b64CurrentId = "";
    }
    for (const job of root._b64Queue.filter(job => job.id === key))
      callbacks = callbacks.concat(job.cbs);
    root._b64Queue = root._b64Queue.filter(job => job.id !== key);
    settleCallbacks(callbacks, "");
  }

  function retireHistory(): void {
    const ids = Object.keys(root.contentCache).concat(Object.keys(root.imageDataById), Object.keys(root._textDecodes), root._b64Queue.map(job => job.id));
    if (root._b64CurrentId !== "")
      ids.push(root._b64CurrentId);
    for (const id of ids)
      retireEntry(id);
  }

  // Parse image metadata from cliphist preview string
  function parseImageMeta(preview) {
    const re = /\[\[\s*binary data\s+([\d\.]+\s*(?:KiB|MiB|GiB|B))\s+(\w+)\s+(\d+)x(\d+)\s*\]\]/i;
    const match = (preview || "").match(re);
    if (!match)
      return null;
    return {
      "size": match[1],
      "fmt": (match[2] || "").toUpperCase(),
      "w": Number(match[3]),
      "h": Number(match[4])
    };
  }
}
