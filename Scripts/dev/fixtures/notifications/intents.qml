import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.Bar.Widgets as BarWidgets
import qs.Modules.Panels.NotificationHistory
import qs.Services.System

ShellRoot {
  id: root
  readonly property var content: probe.find(window.contentItem, item => "rangeCounts" in item)

  function delegateFor(summary) {
    const id = probe.history(summary)?.id;
    return id ? probe.find(window.contentItem, item => item.notificationId === id && "swipeOffset" in item) : null;
  }

  function swipe(summary) {
    const row = delegateFor(summary);
    row.swipeOffset = -row.width;
    row.dismissBySwipe();
  }

  FloatingWindow {
    id: window
    visible: true
    implicitWidth: 900
    implicitHeight: 900
    NotificationHistoryPanel {
      id: panel
      screen: Quickshell.screens[0]
    }
    BarWidgets.NotificationHistory {
      id: badge
    }
  }

  FileView {
    id: saved
    path: NotificationService.historyFile
    blockLoading: true
    printErrors: false
  }

  NotificationProbe {
    id: probe
    steps: [["server", () => probe.serverReady, () => {
      for (const summary of ["filtered", "direct", "kept"])
        probe.send({
                     do: "notify",
                     summary: summary
                   });
    }], ["history", () => probe.history("filtered") && probe.history("direct") && probe.history("kept"), () => {
      NotificationService.updateLastSeenTs();
      probe.check(badge.count === 0, "everything already shown is seen");
    }], ["a later instant", () => Date.now() > NotificationService.lastSeenTs, () => probe.send({
                                                                                                  do: "notify",
                                                                                                  summary: "later"
                                                                                                })], ["a later notification", () => !!probe.history("later"), () => {
                                                                                                  probe.check(badge.count === 1, "only the later notification is unread");
                                                                                                  panel.open();
                                                                                                }], ["open history", () => root.delegateFor("filtered")?.visible && root.delegateFor("filtered").width > 0, () => {
                                                                                                  root.swipe("filtered");
                                                                                                  // The row disappears before its exit animation can end.
                                                                                                  root.content.currentRange = 2;
                                                                                                }], ["removal of a swiped row that was filtered away", () => !probe.history("filtered"), () => {
                                                                                                  probe.check(probe.history("direct") && probe.history("kept") && probe.history("later"), "no other row is removed");
                                                                                                  root.content.currentRange = 1;
                                                                                                }], ["a swiped row", () => root.delegateFor("later")?.visible, () => {
                                                                                                  // The swipe joins this request, so its replacement arrives in time.
                                                                                                  NotificationService.requestHistoryRemoval(probe.history("later").id, 5000);
                                                                                                  root.swipe("later");
                                                                                                  probe.send({
                                                                                                               do: "notify",
                                                                                                               summary: "newer",
                                                                                                               replaces: probe.nativeId("later")
                                                                                                             });
                                                                                                  probe.send({
                                                                                                               do: "notify",
                                                                                                               summary: "marker"
                                                                                                             });
                                                                                                }], ["its replacement", () => probe.history("newer") && probe.history("marker"), () => {
                                                                                                  // Asked for last, with the same delay: once it is gone, the swiped row's turn has passed.
                                                                                                  NotificationService.requestHistoryRemoval(probe.history("marker").id, 5000);
                                                                                                }], ["the end of both delays", () => !probe.history("marker"), () => {
                                                                                                  probe.check(!!probe.history("newer"), "a replacement outlives the swipe of what it replaced");
                                                                                                  const row = root.delegateFor("newer");
                                                                                                  probe.check(row?.height > 0 && row.opacity === 1 && row.swipeOffset === 0, "the replacement is shown in its row");
                                                                                                }], ["rows of today", () => root.delegateFor("direct")?.visible, () => {
                                                                                                  const id = probe.history("direct").id;
                                                                                                  root.swipe("direct");
                                                                                                  probe.check(NotificationService.requestHistoryRemoval(id, 1000), "a repeated request joins the first");
                                                                                                  probe.check(Object.keys(NotificationService.pendingRemovals).length === 1, "one removal is pending per row");
                                                                                                  NotificationService.removeFromHistory(id);
                                                                                                  probe.check(Object.keys(NotificationService.pendingRemovals).length === 0, "a direct removal settles the pending one");
                                                                                                  probe.check(!NotificationService.requestHistoryRemoval(id, 1000), "a removed row is not accepted again");
                                                                                                  root.crossMidnight();
                                                                                                }], ["saved history", () => NotificationService.historySavedRevision === NotificationService.historyRevision, () => {
                                                                                                  saved.reload();
                                                                                                  const text = saved.text();
                                                                                                  probe.check(text.includes("kept") && !text.includes("filtered") && !text.includes("direct"), "the removals are saved");
                                                                                                  NotificationService.requestHistoryRemoval(probe.history("kept").id, 60000);
                                                                                                  NotificationService.clearHistory();
                                                                                                  probe.check(NotificationService.historyModel.count === 0 && Object.keys(NotificationService.pendingRemovals).length === 0, "clearing settles pending removals");
                                                                                                }]]
  }

  // One turn: the shell clock's own tick would restore the real date.
  function crossMidnight() {
    const model = NotificationService.historyModel;
    const now = new Date();
    probe.check(JSON.stringify(content.rangeCounts) === "[2,2,0,0]", "both rows are counted today");
    Time.now = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 0, 0, 1);
    probe.check(JSON.stringify(content.rangeCounts) === "[2,0,2,0]", "midnight moves the counts to yesterday");
    probe.check(!delegateFor("kept").visible && !content.hasNotificationsInCurrentRange(), "midnight empties the today view");
    content.currentRange = 2;
    probe.check(delegateFor("kept").visible && content.hasNotificationsInCurrentRange(), "yesterday shows the same rows");
    const index = model.get(0).summary === "kept" ? 0 : 1;
    const original = model.get(index).timestamp;
    model.setProperty(index, "timestamp", Time.now);
    probe.check(JSON.stringify(content.rangeCounts) === "[2,1,1,0]" && !delegateFor("kept").visible, "a changed timestamp moves its row and counts");
    model.setProperty(index, "timestamp", original);
    Time.now = now;
  }
}
