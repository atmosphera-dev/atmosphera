import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Notification as Popups
import qs.Services.System

// A popup host created after the notification stands in for a new output.
ShellRoot {
  id: root
  readonly property var popupHost: hosts.item?.instances[0] ?? null

  function shows(summary) {
    const id = probe.popup(summary)?.id;
    return !!id && !!probe.find(popupHost?.item?.contentItem, item => item.notificationId === id && item.visible);
  }

  Loader {
    id: hosts
    active: false
    sourceComponent: Popups.Notification {}
  }

  ListModel {
    id: replacement
  }

  NotificationProbe {
    id: probe
    steps: [["server", () => probe.serverReady, () => {
      Settings.data.general.animationDisabled = true;
      probe.send({
                   do: "notify",
                   summary: "waiting"
                 });
    }], ["a notification without an output", () => !!probe.popup("waiting"), () => hosts.active = true], ["the new output shows it", () => root.shows("waiting"), () => {
      probe.check(NotificationService.popupModel.count === 1, "no further notification was needed");
      root.popupHost.notificationModel = replacement;
      probe.check(!root.popupHost.shouldBeActive, "an empty replacement model retires the popups");
      root.popupHost.notificationModel = NotificationService.popupModel;
    }], ["a populated replacement model", () => root.shows("waiting"), () => {
      hosts.active = false;
      hosts.active = true;
      // Emptied before the deferred activation could run.
      NotificationService.dismissAllPopups();
      Qt.callLater(() => root.settled = true);
    }], ["the emptied turn", () => root.settled, () => {
      probe.check(!root.popupHost.active && !root.popupHost.shouldBeActive, "an emptied model shows nothing");
      probe.send({
                   do: "notify",
                   summary: "next"
                 });
    }], ["the next notification", () => root.shows("next"), () => {}]]
  }
  property bool settled: false
}
