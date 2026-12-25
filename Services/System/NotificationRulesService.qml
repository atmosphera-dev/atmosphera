pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import "../../Helpers/NotificationRules.js" as NotificationRules
import qs.Commons

Singleton {
  id: root

  readonly property string rulesFilePath: Settings.configDir + "notification-rules.json"

  property var rules: []

  // An edit is unsaved from save() until its write succeeds. The file does not
  // replace the rules during that time, and a failed edit stays for a retry.
  property var writer: null
  property bool saveAgain: false
  property bool saveFailed: false
  readonly property bool saving: writer !== null

  property FileView rulesFileView: FileView {
    id: rulesFileView
    path: root.rulesFilePath
    watchChanges: true
    printErrors: false

    onFileChanged: root.reloadFile()
    onLoaded: root.applyFile(rulesFileView.text())
    onLoadFailed: function (error) {
      if (error === FileViewError.FileNotFound)
        root.applyRules([]);
      else
        Logger.w("NotificationRulesService", "Could not read rules; keeping the current ones:", FileViewError.toString(error));
    }
  }

  // One view per write: a view skips text equal to its last attempt, even a
  // failed one, and would then never answer a retry.
  Component {
    id: writerComponent
    FileView {
      preload: false
      printErrors: false
      onSaved: root.finishWrite(true)
      onSaveFailed: function (error) {
        Logger.w("NotificationRulesService", "Could not save rules:", FileViewError.toString(error));
        root.finishWrite(false);
      }
    }
  }

  function init() {
  }

  function reloadFile() {
    if (!saving && !saveFailed)
      rulesFileView.reload();
  }

  function applyFile(text) {
    const loaded = NotificationRules.parseRules(text);
    if (loaded)
      applyRules(loaded);
    else
      Logger.w("NotificationRulesService", "Invalid rules file; keeping the current rules");
  }

  function applyRules(loaded) {
    if (!saving && !saveFailed)
      root.rules = loaded;
  }

  function save() {
    root.rules = NotificationRules.usableRules(root.rules);
    if (saving)
      saveAgain = true;
    else
      startWrite();
  }

  function startWrite() {
    writer = writerComponent.createObject(root, {
                                            path: root.rulesFilePath
                                          });
    writer.setText(JSON.stringify({
                                    rules: root.rules
                                  }, null, 4) + "\n");
  }

  function finishWrite(ok) {
    writer.destroy();
    writer = null;
    if (saveAgain) {
      saveAgain = false;
      startWrite();
      return;
    }
    saveFailed = !ok;
    // Picks up an outside change made during the write.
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
