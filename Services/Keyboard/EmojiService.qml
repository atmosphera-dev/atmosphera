pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/EmojiData.js" as EmojiData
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
      usageCounts = EmojiData.recordedUsage(usageCounts, emojiChar, Date.now());
      _saveUsageData();
    }
  }

  // Ensure usage file exists with default content
  function _ensureUsageFileExists() {
    Quickshell.execDetached(["sh", "-c", `mkdir -p "$(dirname "${root.usageFilePath}")" && echo '{}' > "${root.usageFilePath}"`]);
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
    _loadUsageData();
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

  // FileView for usage data
  FileView {
    id: usageFile
    path: root.usageFilePath
    printErrors: false
    watchChanges: false

    onLoaded: {
      try {
        const content = text();
        if (content && content.trim() !== "") {
          const parsed = JSON.parse(content);
          if (parsed && typeof parsed === 'object') {
            root.usageCounts = parsed;
          } else {
            root.usageCounts = {};
          }
        } else {
          root.usageCounts = {};
        }
      } catch (e) {
        root.usageCounts = {};
      }
    }

    onLoadFailed: function (error) {
      root.usageCounts = {};
      Qt.callLater(_ensureUsageFileExists);
    }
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

  // Actually save usage data to file
  function _doSaveUsageData() {
    try {
      const content = JSON.stringify(root.usageCounts);
      Quickshell.execDetached(["sh", "-c", `mkdir -p "$(dirname "${root.usageFilePath}")" && echo '${content}' > "${root.usageFilePath}"`]);
    } catch (e) {
      Logger.e("EmojiService", "Failed to save usage data: " + e.message);
    }
  }

  // Copies emoji to clipboard
  function copy(emojiChar) {
    if (emojiChar) {
      recordUsage(emojiChar);  // Record usage before copying
      Quickshell.execDetached(["sh", "-c", `echo -n "${emojiChar}" | wl-copy`]);
    }
  }
}
