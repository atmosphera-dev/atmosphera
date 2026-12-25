import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.Notifications
import qs.Services.System

// The rules page driven through its own buttons, beside the file it saves to.
Item {
  id: root
  required property var probe
  readonly property bool ready: Settings.isLoaded && I18n.isLoaded
  readonly property bool settled: shellDone && !NotificationRulesService.saving && !NotificationRulesService._reading
  readonly property bool failed: settled && NotificationRulesService.saveFailed
  readonly property var popup: Array.from(tab.resources).find(item => "patternValue" in item)
  readonly property var message: probe.find(tab, item => item.text === I18n.tr("common.editor-save-failed"))
  readonly property var retry: button(tab, "common.retry")
  property bool shellDone: true
  property int writes: 0

  function button(parent, key) {
    return probe.find(parent, item => item.text === I18n.tr(key) && "outlined" in item);
  }

  // The rule in use for an app: its action, or null.
  function action(app) {
    return NotificationRulesService.evaluate(app, "", "");
  }

  function patterns(rules) {
    return rules.map(rule => rule.pattern).join();
  }

  function inUse() {
    return patterns(NotificationRulesService.rules);
  }

  function text() {
    disk.reload();
    disk.waitForJob();
    return disk.text();
  }

  function onDisk() {
    try {
      return patterns(JSON.parse(text()).rules);
    } catch (error) {
      return null;
    }
  }

  function fileText(rules) {
    return JSON.stringify({
                            rules: rules
                          });
  }

  function sh(script, argument) {
    root.shellDone = false;
    shell.command = ["sh", "-ec", script, "sh", disk.path, argument ?? ""];
    shell.running = true;
  }

  // As an editor saves: a new file moved over the old one.
  function replaceFile(rules) {
    sh('printf %s "$2" > "$1.new"; mv "$1.new" "$1"', fileText(rules));
  }

  // Before this returns, unlike sh. A view skips text equal to its last, so
  // each one ends differently.
  function writeNow(rules) {
    writeText(fileText(rules) + " ".repeat(++root.writes));
  }

  function writeText(text) {
    writer.setText(text);
  }

  // Runs in the save between reading the file and writing it, each time the
  // text to write has been worked out.
  function beforeWrite(act) {
    const save = NotificationRulesService._saving;
    save.bytesChanged.connect(() => act(save.bytes));
  }

  // Runs once the save has replaced the file and before it can look at it: the
  // call is queued ahead of the answer to the write.
  function afterWrite(act) {
    beforeWrite(bytes => Qt.callLater(() => {
      let reads = 0;
      while (text() !== bytes && reads < 100000)
        reads++;
      probe.check(text() === bytes, "the save reached the file");
      act(bytes);
    }));
  }

  function row(pattern) {
    return probe.find(tab, item => "isRegex" in item && item.pattern === pattern);
  }

  function rowButton(pattern, index) {
    return Array.from(row(pattern).children).filter(item => "tooltipText" in item)[index];
  }

  function editButton(pattern) {
    return rowButton(pattern, 0);
  }

  function deleteButton(pattern) {
    return rowButton(pattern, 1);
  }

  function enter(pattern) {
    probe.find(popup.contentItem, item => "editCommitted" in item).text = pattern;
    button(popup.contentItem, "common.save").activate();
  }

  function add(pattern) {
    button(tab, "panels.notifications.rules-add").activate();
    probe.check(popup.opened, "the editor opens for " + pattern);
    enter(pattern);
  }

  Process {
    id: shell
    onExited: code => {
      root.probe.check(code === 0, "fixture file step");
      root.shellDone = true;
    }
  }

  FileView {
    id: disk
    path: NotificationRulesService.rulesFilePath
    blockLoading: true
    printErrors: false
  }

  FileView {
    id: writer
    path: disk.path
    preload: false
    blockWrites: true
    printErrors: false
  }

  FloatingWindow {
    visible: true
    implicitWidth: 800
    implicitHeight: 600
    RulesSubTab {
      id: tab
      anchors.fill: parent
    }
  }
}
