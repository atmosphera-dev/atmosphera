pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/NotificationRules.js" as NotificationRules
import qs.Commons

Singleton {
  id: root

  readonly property string rulesFilePath: Settings.configDir + "notification-rules.json"

  // What the file last held, and the edits it is not known to hold yet. The
  // rules in use are both together, so neither can replace the other.
  property var _state: ({
                          file: [],
                          edits: []
                        })
  readonly property var rules: NotificationRules.applyEdits(_state.file, _state.edits)

  // The last write whose read back failed, with the number of edits it holds.
  // Finding exactly these bytes later proves that it did succeed.
  property var _unconfirmed: null

  property var _reading: null
  property var _saving: null
  property bool saveFailed: false
  readonly property bool saving: _saving !== null

  // Only watches. Each read and each save is an object of its own, so what an
  // older one finds cannot replace what a newer one settled.
  property FileView rulesFileView: FileView {
    id: rulesFileView
    path: root.rulesFilePath
    preload: false
    watchChanges: true
    printErrors: false

    onFileChanged: {
      rulesFileView.reload();
      root.reloadFile();
    }
  }

  Component.onCompleted: reloadFile()

  Component {
    id: readComponent
    FileView {
      id: read
      path: root.rulesFilePath
      printErrors: false
      onLoaded: root.finishRead(read, text(), "")
      onLoadFailed: function (error) {
        root.finishRead(read, null, error === FileViewError.FileNotFound ? "" : FileViewError.toString(error));
      }
    }
  }

  // Writes the pending edits onto the file and reads it back: a FileView
  // reports a failed final rename as saved.
  Component {
    id: saveComponent
    Scope {
      id: save
      property int editCount: 0
      property string bytes: ""
      property bool written: false

      // The text is null for a missing file, the only one to start from nothing.
      // Another program can still write between the last read and the rename;
      // only a lock that every editor respects could close that moment. (0.15.8
      // always overwrote the whole file from memory.)
      function write(text) {
        for (let round = 0; round < 3; round++) {
          const current = text === null ? [] : NotificationRules.parseRules(text);
          if (!current) {
            root.finishSave(save, "the file holds no readable rules");
            return;
          }
          if (root.confirmWrite(text) && !root._state.edits.length) {
            bytes = text;
            root.finishSave(save, "");
            return;
          }
          editCount = root._state.edits.length;
          bytes = NotificationRules.serialize(NotificationRules.applyEdits(current, root._state.edits));
          const latest = recheck.read();
          if (latest === text) {
            writer.setText(bytes);
            return;
          }
          text = latest;
        }
        root.finishSave(save, "the file keeps changing");
      }

      FileView {
        path: root.rulesFilePath
        printErrors: false
        onLoaded: save.write(text())
        onLoadFailed: function (error) {
          if (error === FileViewError.FileNotFound)
            save.write(null);
          else
            root.finishSave(save, FileViewError.toString(error));
        }
      }
      FileView {
        id: recheck
        property int failure: FileViewError.Success
        path: root.rulesFilePath
        preload: false
        blockAllReads: true
        printErrors: false
        onLoadFailed: function (error) {
          failure = error;
        }

        // Blocks, so that nothing runs between this and the write. The text,
        // null for a missing file, undefined for one that cannot be read.
        function read() {
          failure = FileViewError.Success;
          reload();
          const found = text();
          if (failure === FileViewError.Success)
            return found;
          return failure === FileViewError.FileNotFound ? null : undefined;
        }
      }
      FileView {
        id: writer
        path: root.rulesFilePath
        preload: false
        printErrors: false
        onSaved: {
          save.written = true;
          reader.path = root.rulesFilePath;
        }
        onSaveFailed: function (error) {
          root.finishSave(save, FileViewError.toString(error));
        }
      }
      FileView {
        id: reader
        printErrors: false
        onLoaded: root.finishSave(save, text() === save.bytes ? "" : "the saved file differs")
        onLoadFailed: function (error) {
          root.finishSave(save, FileViewError.toString(error));
        }
      }
    }
  }

  function init() {
  }

  function dropRead() {
    _reading?.destroy();
    _reading = null;
  }

  // A save reads for itself, and is followed by a new read.
  function reloadFile() {
    dropRead();
    if (!saving)
      _reading = readComponent.createObject(root);
  }

  // The text is null for a missing file.
  function finishRead(read, text, error) {
    if (read !== _reading)
      return;
    dropRead();
    if (error)
      Logger.w("NotificationRulesService", "Could not read rules; keeping the current ones:", error);
    else if (text === null)
      applyRules([]);
    else
      applyFile(text);
  }

  // Whether the text is the unconfirmed write. Its edits are then in the file
  // and must not be replayed: several of them could reorder the rules.
  function confirmWrite(text) {
    if (!_unconfirmed || text !== _unconfirmed.bytes)
      return false;
    _state = {
      file: NotificationRules.parseRules(text),
      edits: _state.edits.slice(_unconfirmed.editCount)
    };
    _unconfirmed = null;
    if (!saving && !_state.edits.length)
      saveFailed = false;
    return true;
  }

  function applyFile(text) {
    if (confirmWrite(text))
      return;
    const loaded = NotificationRules.parseRules(text);
    if (loaded)
      applyRules(loaded);
    else
      Logger.w("NotificationRulesService", "Invalid rules file; keeping the current rules");
  }

  function applyRules(loaded) {
    _state = {
      file: loaded,
      edits: _state.edits
    };
  }

  // The target is the rule as it was shown, or null for a new one.
  function setRule(target, fields) {
    record(NotificationRules.editOf(rules, target, fields));
  }

  function removeRule(target) {
    record(NotificationRules.editOf(rules, target, null));
  }

  function record(edit) {
    if (!edit)
      return;
    _state = {
      file: _state.file,
      edits: _state.edits.concat([edit])
    };
    save();
  }

  // Also the retry. Edits made while one save runs are saved after it.
  function save() {
    if (saving)
      return;
    dropRead();
    _saving = saveComponent.createObject(root);
  }

  function finishSave(save, error) {
    if (save !== _saving)
      return;
    const later = _state.edits.slice(save.editCount);
    const more = save.editCount > 0 && later.length > 0;
    if (error) {
      Logger.w("NotificationRulesService", "Could not save rules:", error);
      if (save.written)
        _unconfirmed = {
          bytes: save.bytes,
          editCount: save.editCount
        };
    } else {
      _state = {
        file: NotificationRules.parseRules(save.bytes),
        edits: later
      };
      _unconfirmed = null;
    }
    _saving = null;
    save.destroy();
    if (more) {
      root.save();
      return;
    }
    saveFailed = error !== "";
    // Picks up an outside change made during the save.
    reloadFile();
  }

  function evaluate(appName, summary, body) {
    const haystack = [appName || "", summary || "", body || ""].join(" ");
    for (let i = 0; i < root.rules.length; i++) {
      const r = root.rules[i];
      const pattern = (r.pattern || "").trim();
      if (pattern === "")
        continue;
      let matched = false;
      if (pattern.length >= 3 && pattern.startsWith("/") && pattern.endsWith("/")) {
        try {
          matched = new RegExp(pattern.slice(1, -1)).test(haystack);
        } catch (e) {
          Logger.w("NotificationRulesService", "Invalid regex:", pattern, e);
        }
      } else if (pattern.includes("*")) {
        try {
          const reStr = pattern.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*");
          matched = new RegExp(reStr, "i").test(haystack);
        } catch (e) {
          matched = haystack.toLowerCase().includes(pattern.toLowerCase());
        }
      } else {
        matched = haystack.toLowerCase().includes(pattern.toLowerCase());
      }
      if (matched) {
        const a = (r.action || "block").toLowerCase();
        if (a === "mute" || a === "hide")
          return a;
        if (a === "silence")
          return "hide";
        return "block";
      }
    }
    return null;
  }
}
