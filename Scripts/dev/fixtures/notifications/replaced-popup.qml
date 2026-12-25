import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Notification as Popups
import qs.Services.System

// Popups that their sender replaces while they are leaving.
ShellRoot {
  id: root
  readonly property var popupHost: popups.instances[0]?.item ?? null

  function card(summary) {
    const id = probe.popup(summary)?.id;
    return id ? probe.find(popupHost?.contentItem, item => item.notificationId === id && "swipeOffsetY" in item) : null;
  }

  // Time in ms, or 0 for a popup that stays.
  function notify(summary, timeout, replaces) {
    probe.send({
                 do: "notify",
                 summary: summary,
                 timeout: timeout,
                 replaces: replaces
               });
  }

  Popups.Notification {
    id: popups
  }

  NotificationProbe {
    id: probe
    steps: [["server", () => probe.serverReady, () => {
      Settings.data.notifications.respectExpireTimeout = true;
      // Cards take 3 s to leave, so that a replacement arrives in time.
      Settings.data.general.animationSpeed = 0.15;
      root.notify("old", 300, 0);
    }], ["an expired card", () => root.card("old")?.isRemoving, () => root.notify("new", 0, probe.nativeId("old"))], ["its replacement", () => !!probe.popup("new"), () => {
      // Its time starts later, so it leaves after the replaced card would have.
      root.notify("marker", 300, 0);
    }], ["a later card", () => root.card("marker")?.isRemoving, () => {}], ["the end of the later card", () => !probe.popup("marker"), () => {
      const card = root.card("new");
      probe.check(!!card, "a replacement outlives the popup it replaced");
      probe.check(card?.isRemoving === false && card.opacityValue === 1 && Math.abs(card.slideOffset) < 1, "the replacement is shown");
      if (!card)
        return;
      card.animateOut();
      root.notify("closed", 0, probe.nativeId("new"));
    }], ["a replacement of a closed card", () => !!probe.history("closed"), () => {
      probe.check(!root.card("closed") || root.card("closed").isRemoving, "a card that was closed by hand stays closed");
    }], ["the end of the closed card", () => !probe.popup("closed"), () => {
      probe.check(!!probe.history("closed"), "its replacement is in the history");
      root.notify("clicked", 300, 0);
    }], ["a card that expires", () => root.card("clicked")?.isRemoving, () => {
      root.card("clicked").animateOut();
      root.notify("late", 0, probe.nativeId("clicked"));
    }], ["a replacement of a card closed while it expired", () => !!probe.history("late"), () => {
      probe.check(!root.card("late") || root.card("late").isRemoving, "a card that was closed by hand while it expired stays closed");
    }], ["the end of that card", () => !probe.popup("late"), () => root.notify("hovered", 300, 0)], ["another card that expires", () => root.card("hovered")?.isRemoving, () => {
      // The pointer was on it a moment ago.
      NotificationService.pauseTimeout(probe.popup("hovered").id);
      root.notify("own time", 300, probe.nativeId("hovered"));
    }], ["the end of the replacement's own time", () => root.card("own time")?.isRemoving, () => {}]]
  }
}
