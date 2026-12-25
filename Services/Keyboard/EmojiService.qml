pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/EmojiData.js" as EmojiData
import "../../Helpers/EmojiHistory.js" as EmojiHistory
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import qs.Commons

// Manages emoji data loading, searching, and clipboard operations
Singleton {
  id: root

  property var emojis: []
  property bool loaded: false

  // Usage tracking for popular emojis
  // Format: { "emoji": { count: number, lastUsed: timestamp } }
  property var usageCounts: ({})

  // File path for persisting usage data
  readonly property string usageFilePath: Settings.cacheDir + "emoji_usage.json"

  // Uses recorded before the stored history was read; they join it, never replace it.
  property bool _historyRead: false
  property var _earlyUses: []
  property string _historyReadProblem: ""
  // The exact text being saved, or null. Newer uses wait for it to settle.
  property var _savingHistory: null
  property bool _historyChanged: false

  // Searches emojis based on query
  function search(query) {
    if (!loaded && emojis.length === 0) {
      return [];
    }

    if (!query || query.trim() === "") {
      return emojis;
    }

    const terms = query.toLowerCase().split(" ").filter(t => t);
    const results = emojis.filter(emoji => {
      for (let term of terms) {
        const emojiMatch = emoji.emoji.toLowerCase().includes(term);
        const nameMatch = emoji.name.toLowerCase().includes(term);
        const keywordMatch = emoji.keywords.some(kw => kw.toLowerCase().includes(term));
        const categoryMatch = emoji.category.toLowerCase().includes(term);

        if (!emojiMatch && !nameMatch && !keywordMatch && !categoryMatch) {
          return false;
        }
      }
      return true;
    });

    return results;
  }

  function _getPopularEmojis(limit) {
    var emojisWithUsage = emojis.map(function (emoji) {
      const usage = EmojiData.usageOf(usageCounts, emoji.emoji);
      return {
        emoji: emoji,
        usageCount: usage.count,
        lastUsed: usage.lastUsed
      };
    }).filter(function (item) {
      return item.usageCount > 0;
    });

    // Sort by last used timestamp (descending - most recent first)
    // Then by usage count if timestamps are equal
    emojisWithUsage.sort(function (a, b) {
      if (b.lastUsed !== a.lastUsed) {
        return b.lastUsed - a.lastUsed;
      }
      if (b.usageCount !== a.usageCount) {
        return b.usageCount - a.usageCount;
      }
      return a.emoji.name.localeCompare(b.emoji.name);
    });

    // Return the emoji objects limited by the specified count
    return emojisWithUsage.slice(0, limit).map(function (item) {
      return item.emoji;
    });
  }

  function getCategoriesWithCounts() {
    if (!loaded && emojis.length === 0) {
      return [];
    }

    return EmojiData.categoryCounts(emojis);
  }

  function getEmojisByCategory(category) {
    if (!loaded && emojis.length === 0) {
      return [];
    }

    if (category === "recent") {
      return _getPopularEmojis(25);
    }

    return emojis.filter(function (emoji) {
      return emoji.category === category;
    });
  }

  // Record emoji usage
  function recordUsage(emojiChar) {
    if (emojiChar) {
      const now = Date.now();
      usageCounts = EmojiData.recordedUsage(usageCounts, emojiChar, now);
      if (_historyRead)
        _saveUsageData();
      else
        _earlyUses = _earlyUses.concat([
                                         {
                                           emoji: emojiChar,
                                           at: now
                                         }
                                       ]);
    }
  }

  // Create the history file only when nothing is there. A file that appeared
  // since the failed read is left alone and read on the next try.
  function _ensureUsageFileExists() {
    const helper = Quickshell.shellDir + "/Scripts/python/src/keyboard/ensure-emoji-history.py";
    OwnedProcess.run(root, ["timeout", "10", "python3", "-B", helper, root.usageFilePath], null, function (result) {
      const outcome = result.stdout.trim();
      if (result.success && outcome === "created")
        root._settleHistoryRead(EmojiHistory.parse(""));
      else if (result.success && outcome === "existing")
        root._retryHistoryRead("the path is already taken");
      else
        root._retryHistoryRead("could not create the file: " + (result.stderr.trim().split("\n").pop() || result.error));
    });
  }

  function _settleHistoryRead(stored) {
    const uses = _earlyUses;
    _earlyUses = [];
    _historyRead = true;
    _historyReadProblem = "";
    usageCounts = EmojiHistory.replay(stored, uses);
    if (uses.length > 0)
      _saveUsageData();
  }

  // The stored history is unknown, so nothing may be written over it yet.
  function _retryHistoryRead(problem) {
    if (problem !== _historyReadProblem)
      Logger.w("EmojiService", "Emoji history not read, will retry:", problem);
    _historyReadProblem = problem;
    historyReadRetry.restart();
  }

  // File paths
  readonly property string userEmojiPath: Settings.configDir + "emoji.json"
  readonly property string builtinEmojiPath: `${Quickshell.shellDir}/Assets/Launcher/emoji.json`

  // Internal data
  property var _userEmojiData: []
  property var _builtinEmojiData: []
  property int _pendingLoads: 0

  // Initialize on component completion
  Component.onCompleted: {
    _loadEmojis();
  }

  // File loaders
  FileView {
    id: userEmojiFile
    path: root.userEmojiPath
    printErrors: false
    watchChanges: false

    onLoaded: {
      _userEmojiData = root._admitCorpus("user", text());
      _onLoadComplete();
    }

    onLoadFailed: function (error) {
      _userEmojiData = [];
      _onLoadComplete();
    }
  }

  FileView {
    id: builtinEmojiFile
    path: root.builtinEmojiPath
    printErrors: false
    watchChanges: false

    onLoaded: {
      _builtinEmojiData = root._admitCorpus("builtin", text());
      _onLoadComplete();
    }

    onLoadFailed: function (error) {
      _builtinEmojiData = [];
      _onLoadComplete();
    }
  }

  // Invalid rows are counted in the log, never quoted.
  function _admitCorpus(source, content) {
    const corpus = EmojiData.parseCorpus(content);
    for (const reason of Object.keys(corpus.rejected))
      Logger.w("EmojiService", "Ignored", corpus.rejected[reason], source, "emoji entries:", reason);
    return corpus.records;
  }

  // Load emoji files
  function _loadEmojis() {
    _pendingLoads = 2;
    userEmojiFile.reload();
    builtinEmojiFile.reload();
  }

  // Called when one file finishes loading
  function _onLoadComplete() {
    _pendingLoads--;
    if (_pendingLoads <= 0) {
      _finalizeEmojis();
    }
  }

  // Merge and deduplicate emojis
  function _finalizeEmojis() {
    emojis = EmojiData.mergeCorpora(_builtinEmojiData, _userEmojiData);
    loaded = true;
  }

  // Reads the stored history once, as soon as the path is known.
  FileView {
    id: usageFile
    path: root.usageFilePath
    printErrors: false
    watchChanges: false

    onLoaded: {
      if (!root._historyRead)
        root._settleHistoryRead(EmojiHistory.parse(text()));
    }

    onLoadFailed: function (error) {
      if (root._historyRead)
        return;
      if (error === FileViewError.FileNotFound)
        Qt.callLater(root._ensureUsageFileExists);
      else
        root._retryHistoryRead(FileViewError.toString(error));
    }
  }

  Timer {
    id: historyReadRetry
    interval: 5000
    onTriggered: root._loadUsageData()
  }

  // Writes a temporary file and renames it over the history.
  FileView {
    id: usageWriter
    preload: false
    atomicWrites: true
    printErrors: false

    // A FileView forgets an operation started from its own completion signal,
    // so whatever follows a failed write starts later.
    onSaved: root._checkSavedHistory()
    onSaveFailed: function (error) {
      Qt.callLater(root._settleHistorySave, FileViewError.toString(error));
    }
  }

  // A failed rename is not reported by the writer; the file itself is the proof.
  FileView {
    id: usageReadback
    printErrors: false

    onLoaded: root._settleHistorySave(text() === root._savingHistory ? "" : "the file holds other content")
    onLoadFailed: function (error) {
      root._settleHistorySave(FileViewError.toString(error));
    }
  }

  Timer {
    id: historySaveRetry
    interval: 5000
    onTriggered: root._doSaveUsageData()
  }

  // Timer for debouncing usage data saves
  Timer {
    id: saveTimer
    interval: 1000
    repeat: false
    onTriggered: _doSaveUsageData()
  }

  // Load usage data
  function _loadUsageData() {
    usageFile.reload();
  }

  // Save usage data with debounce
  function _saveUsageData() {
    saveTimer.restart();
  }

  // Save the newest history, one write at a time
  function _doSaveUsageData() {
    if (_savingHistory !== null) {
      _historyChanged = true;
      return;
    }
    historySaveRetry.stop();
    _historyChanged = false;
    _savingHistory = JSON.stringify(root.usageCounts);
    _setFile(usageWriter);
    usageWriter.setText(_savingHistory);
  }

  // Clearing the path first drops what the view remembers of the file: a retry of
  // the same text is written again, and a check reads the disk.
  function _setFile(view) {
    view.path = "";
    view.path = root.usageFilePath;
  }

  function _checkSavedHistory() {
    _setFile(usageReadback);
  }

  function _settleHistorySave(problem) {
    if (_savingHistory === null)
      return;
    _savingHistory = null;
    if (problem)
      Logger.w("EmojiService", "Emoji history not saved, will retry:", problem);
    if (_historyChanged)
      _doSaveUsageData();
    else if (problem)
      historySaveRetry.restart();
  }

  // Copies emoji to clipboard
  function copy(emojiChar) {
    if (emojiChar) {
      recordUsage(emojiChar);  // Record usage before copying
      OwnedProcess.run(root, ["wl-copy"], emojiChar, function (result) {
        if (!result.success)
          Logger.w("EmojiService", "Could not copy the emoji:", result.error);
      });
    }
  }
}
