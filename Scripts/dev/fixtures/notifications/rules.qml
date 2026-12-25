import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.Notifications
import qs.Services.System

ShellRoot {
  id: root
  readonly property string path: NotificationRulesService.rulesFilePath
  property bool shellDone: false
  readonly property var message: probe.find(window.contentItem, item => item.text === I18n.tr("common.editor-save-failed"))
  readonly property var retry: probe.find(window.contentItem, item => item.text === I18n.tr("common.retry") && "outlined" in item)

  function action(app) {
    return NotificationRulesService.evaluate(app, "", "");
  }

  function sh(script) {
    root.shellDone = false;
    shell.command = ["sh", "-ec", script, "sh", path];
    shell.running = true;
  }

  function edit(pattern) {
    NotificationRulesService.rules = NotificationRulesService.rules.concat([
                                                                             {
                                                                               pattern: pattern,
                                                                               action: "hide"
                                                                             }
                                                                           ]);
    NotificationRulesService.save();
  }

  Process {
    id: shell
    onExited: code => {
      probe.check(code === 0, "fixture file step");
      root.shellDone = true;
    }
  }

  FileView {
    id: disk
    path: root.path
    blockLoading: true
    printErrors: false
  }

  FloatingWindow {
    id: window
    visible: true
    implicitWidth: 800
    implicitHeight: 600
    RulesSubTab {
      anchors.fill: parent
    }
  }

  function onDisk(pattern) {
    disk.reload();
    return disk.text().includes(pattern);
  }

  NotificationProbe {
    id: probe
    useProducer: false
    steps: [["settings", () => Settings.isLoaded && I18n.isLoaded, () => {
      NotificationRulesService.init();
      root.edit("first");
    }], ["the first save", () => root.onDisk("first"), () => {
      probe.check(!NotificationRulesService.saveFailed && !root.message.visible, "a saved edit shows no error");
      root.sh('printf \'{"rules":[{"pattern":"outside","action":"mute"}]}\' > "$1.new"; mv "$1.new" "$1"');
    }], ["an outside change reaches filtering", () => root.action("outside") === "mute", () => {
      probe.check(root.action("first") === null, "the outside change replaces the rules");
      root.sh('printf \'{"rules":[\' > "$1"');
    }], ["an unfinished file", () => root.shellDone, () => root.sh('printf \'{"rules":[{"pattern":"finished","action":"block"}]}\' > "$1"')], ["the finished file", () => root.action("finished") === "block", () => root.sh('chmod 0400 "$1"')], ["a file that cannot be written", () => root.shellDone, () => root.edit("kept")], ["the failed save", ()
                                                                                                                                                                                                                                                                                                                                     => NotificationRulesService.saveFailed,
                                                                                                                                                                                                                                                                                                                                     () => {
                                                                                                                                                                                                                                                                                                                                       probe.check(root.action("kept")
                                                                                                                                                                                                                                                                                                                                                   === "hide" &&
                                                                                                                                                                                                                                                                                                                                                   !root.onDisk("kept"),
                                                                                                                                                                                                                                                                                                                                                   "the unsaved edit stays in use");
                                                                                                                                                                                                                                                                                                                                       probe.check(root.message.visible
                                                                                                                                                                                                                                                                                                                                                   && root.retry.visible,
                                                                                                                                                                                                                                                                                                                                                   "the failure is shown with a retry");
                                                                                                                                                                                                                                                                                                                                       root.retry.activate();
                                                                                                                                                                                                                                                                                                                                     }], ["a second failure", ()
                                                                                                                                                                                                                                                                                                                                          => NotificationRulesService.saveFailed
                                                                                                                                                                                                                                                                                                                                             && !NotificationRulesService.saving,
                                                                                                                                                                                                                                                                                                                                          () => {
                                                                                                                                                                                                                                                                                                                                            probe.check(root.action(
                                                                                                                                                                                                                                                                                                                                                          "kept")
                                                                                                                                                                                                                                                                                                                                                        === "hide",
                                                                                                                                                                                                                                                                                                                                                        "the edit survives a failed retry");
                                                                                                                                                                                                                                                                                                                                            root.sh('chmod 0600 "$1"');
                                                                                                                                                                                                                                                                                                                                          }], ["a writable file", ()
                                                                                                                                                                                                                                                                                                                                               => root.shellDone, ()
                                                                                                                                                                                                                                                                                                                                               => root.retry.activate()],
      ["the retried save", () => !NotificationRulesService.saveFailed && root.onDisk("kept"), () => {
        probe.check(root.onDisk("finished") && !root.message.visible, "a retry saves every rule and clears the error");
        root.edit("one");
        root.edit("two");
      }], ["two quick saves", () => root.onDisk("two") && !NotificationRulesService.saving, () => {
        probe.check(root.action("one") === "hide" && root.action("two") === "hide" && root.onDisk("one"), "the later save holds both edits");
        root.sh('rm "$1"');
      }], ["a deleted file clears the rules", () => root.action("finished") === null, () => {}]]
  }
}
