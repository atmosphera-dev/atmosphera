import QtQuick
import Quickshell
import qs.Services.System

ShellRoot {
  id: root
  property string residentId: ""
  property string historyActions: ""
  readonly property bool idle: NotificationService.popupModel.count === 0

  function actionSignals(summary) {
    return probe.count("ActionInvoked", event => event.arguments[0] === probe.nativeId(summary));
  }

  function closed(summary) {
    return probe.seen("NotificationClosed", event => event.arguments[0] === probe.nativeId(summary));
  }

  NotificationProbe {
    id: probe
    steps: [["server", () => probe.serverReady, () => {
      probe.send({
                   do: "notify",
                   summary: "plain",
                   actions: ["open"]
                 });
      probe.send({
                   do: "notify",
                   summary: "resident",
                   actions: ["open", "stop"],
                   resident: true
                 });
      probe.send({
                   do: "notify",
                   summary: "gone",
                   actions: ["open"]
                 });
    }], ["three popups with history", () => probe.popup("plain") && probe.popup("resident") && probe.popup("gone") && probe.history("gone"), () => {
      const id = probe.popup("plain").id;
      probe.check(!NotificationService.invokeActionAndSuppressClose(id, "missing"), "an action the sender does not offer fails");
      probe.check(probe.popup("plain").actionsJson.includes("open"), "a failed action keeps the row's actions");
      probe.check(NotificationService.invokeActionAndSuppressClose(id, "open"), "a live action is issued");
      probe.check(!!probe.popup("plain"), "the popup stays for its exit animation");
      probe.check(!NotificationService.popupState[id].notification && !NotificationService.popupState[id].watcher, "the closed notification is retired at once");
      NotificationService.dismissPopup(id);
    }], ["plain action signal and close", () => root.actionSignals("plain") && root.closed("plain"), () => {
      probe.check(!!probe.history("plain"), "history survives the close");
      root.residentId = probe.popup("resident").id;
      probe.check(NotificationService.invokeActionAndSuppressClose(root.residentId, "open"), "a resident action is issued");
      probe.check(!!NotificationService.popupState[root.residentId].notification, "a resident notification stays live");
      NotificationService.dismissPopup(root.residentId);
    }], ["resident action signal", () => root.actionSignals("resident"), () => probe.send({
                                                                                            do: "close",
                                                                                            id: probe.nativeId("resident")
                                                                                          })], ["resident closed by its sender", () => root.closed("resident"), () => {
                                                                                            const entry = NotificationService.popupState[root.residentId];
                                                                                            probe.check(!!entry && !entry.notification && !entry.watcher, "a later close retires the resident notification");
                                                                                            probe.check(NotificationService.quickshellIdToInternalId[probe.nativeId("resident")] === undefined, "a later close retires the ID mapping");
                                                                                            probe.check(!!probe.history("resident"), "resident history survives the close");
                                                                                            probe.send({
                                                                                                         do: "close",
                                                                                                         id: probe.nativeId("gone")
                                                                                                       });
                                                                                          }], ["sender closed the last one", () => root.closed("gone") && root.idle, () => {
                                                                                            const id = probe.history("gone").id;
                                                                                            root.historyActions = probe.history("gone").actionsJson;
                                                                                            probe.check(!NotificationService.invokeAction(id, "open"), "history without a live sender reports failure");
                                                                                            probe.check(probe.history("gone").actionsJson === root.historyActions, "the unavailable action stays on its row");
                                                                                            // Ordered after any stray signal: the producer answers this next.
                                                                                            probe.send({
                                                                                                         do: "notify",
                                                                                                         summary: "fence",
                                                                                                         actions: ["open"]
                                                                                                       });
                                                                                          }], ["fence", () => !!probe.popup("fence"), () => NotificationService.invokeAction(probe.popup("fence").id, "open")], ["fence action signal", () => root.actionSignals("fence"), () => {
                                                                                            probe.check(root.actionSignals("gone") === 0, "nothing is sent for the unavailable action");
                                                                                            probe.check(root.actionSignals("plain") === 1 && root.actionSignals("resident") === 1, "each action is sent once");
                                                                                            probe.check(probe.events.filter(event => event.event === "ActionInvoked").every(event => event.fromServer), "actions come from the notification server");
                                                                                            root.reentry();
                                                                                          }]]
  }

  // Service state cases the real server cannot be made to produce on demand.
  function reentry() {
    const entry = {
      data: {
        id: "fake",
        actionsJson: "[1]"
      },
      historyData: {
        id: "fake",
        actionsJson: "[1]"
      },
      nativeId: 987654,
      popupWanted: true,
      historyWanted: true,
      imageRequests: [],
      watcher: null,
      invoking: false,
      keepPopupOnClose: false,
      closedWhileKept: false
    };
    let nested = true;
    const native = {
      actions: [
        {
          identifier: "twice",
          invoke: () => nested = NotificationService.invokeAction("fake", "twice")
        },
        {
          identifier: "throws",
          invoke: () => {
            NotificationService.nativeClosed(entry, native);
            throw new Error("fixture");
          }
        }
      ]
    };
    entry.notification = native;
    NotificationService.popupState.fake = entry;
    probe.check(NotificationService.invokeAction("fake", "twice") && !nested, "a nested call cannot repeat the action in flight");
    entry.data.actionsJson = "[1]";
    // A newer notification took the numeric ID before the old one closed.
    NotificationService.quickshellIdToInternalId[987654] = "newer";
    probe.check(!NotificationService.invokeActionAndSuppressClose("fake", "throws"), "a throwing action reports failure");
    probe.check(entry.data.actionsJson === "[1]", "a throwing action stays available on its row");
    probe.check(!entry.popupWanted && !entry.keepPopupOnClose && !entry.closedWhileKept, "a close during the failure still dismisses the popup");
    probe.check(NotificationService.quickshellIdToInternalId[987654] === "newer", "a stale close leaves the newer mapping");
    delete NotificationService.quickshellIdToInternalId[987654];
    delete NotificationService.popupState.fake;
  }
}
