import QtQuick
import QtTest
import Quickshell
import qs.Commons
import qs.Modules.Notification as Popups
import qs.Modules.Panels.NotificationHistory
import qs.Services.Compositor
import qs.Services.System

// Clicks on notifications, next to a window that is only named like their sender.
ShellRoot {
  id: root
  property int focused: 0
  // Where a row is clicked.
  readonly property point rowPoint: Qt.point(150, 15)
  readonly property var popupHost: popups.instances[0]?.item ?? null

  function row(summary) {
    const id = probe.history(summary)?.id;
    return id ? probe.find(window.contentItem, item => item.notificationId === id && "listIndex" in item) : null;
  }

  function card(summary) {
    const id = probe.popup(summary)?.id;
    return id ? probe.find(popupHost?.contentItem, item => item.notificationId === id && "swipeOffsetY" in item) : null;
  }

  // A panel is open before its rows have their places, so the click has to land in the list.
  function rowShown(summary) {
    const item = row(summary);
    const list = probe.find(window.contentItem, child => "expandedId" in child);
    if (!panel.isPanelVisible || !panel.interactionActive || !item?.visible || !list)
      return false;
    return list.contains(list.mapFromItem(item, rowPoint.x, rowPoint.y));
  }

  // The windows focused by one click.
  function click(item, x, y) {
    focused = 0;
    input.mouseClick(item, x, y, Qt.LeftButton, Qt.NoModifier, -1);
    return focused;
  }

  function clickRow(summary) {
    return click(row(summary), rowPoint.x, rowPoint.y);
  }

  function clickCard(summary) {
    const item = card(summary);
    return click(item, item.width / 2, item.height / 2);
  }

  QtObject {
    id: compositor
    readonly property var windows: [
      {
        id: 1,
        appId: "org.example.fixture-other",
        title: "Unrelated"
      }
    ]
    readonly property var focusedWindowId: null
    function focusWindow() {
      root.focused++;
    }
  }

  TestEvent {
    id: input
  }

  Popups.Notification {
    id: popups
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
  }

  NotificationProbe {
    id: probe
    steps: [["server", () => probe.serverReady && !!CompositorService.backend, () => {
      Settings.data.general.animationDisabled = true;
      Settings.data.notifications.respectExpireTimeout = true;
      CompositorService.backend = compositor;
      CompositorService.reconcileWindows();
      for (const [summary, actions] of [["gone", ["default"]], ["live", ["default"]], ["plain", []], ["other", []]])
        probe.send({
                     do: "notify",
                     summary: summary,
                     actions: actions
                   });
    }], ["history", () => probe.history("gone") && probe.history("live") && probe.history("plain") && probe.history("other"), () => probe.send({
                                                                                                                                                 do: "close",
                                                                                                                                                 id: probe.nativeId("gone")
                                                                                                                                               })], ["a sender that is gone", () => probe.seen("NotificationClosed", event => event.arguments[0] === probe.nativeId("gone")), () => panel.open()], ["the open history", () => root.rowShown("gone"), () => {
                                                                                                                                                 probe.check(root.clickRow("gone") === 0, "an action that is gone focuses no window");
                                                                                                                                                 probe.check(panel.interactionActive, "and leaves the history open");
                                                                                                                                                 panel.open();
                                                                                                                                               }], ["the same history", () => root.rowShown("plain"), () => {
                                                                                                                                                 probe.check(root.clickRow("plain") === 1, "a notification without an action focuses its sender's window");
                                                                                                                                                 probe.check(!panel.interactionActive, "and closes the history");
                                                                                                                                               }], ["the closed history", () => !panel.isPanelOpen, () => panel.open()], ["the history again", () => root.rowShown("live"), () => {
                                                                                                                                                 probe.check(root.clickRow("live") === 0, "a live action focuses no window");
                                                                                                                                                 probe.check(!panel.interactionActive, "but closes the history");
                                                                                                                                               }], ["the live action", () => probe.seen("ActionInvoked", event => event.arguments[0] === probe.nativeId("live") && event.arguments[1] === "default"), () => {
                                                                                                                                                 // The card offers an action that its sender no longer has.
                                                                                                                                                 NotificationService.updateModel(NotificationService.popupModel, probe.popup("plain").id, "actionsJson", '[{"identifier":"default","text":"Open"}]');
                                                                                                                                               }], ["a card", () => root.card("plain")?.width > 0 && root.card("other") && root.popupHost.width === root.popupHost.implicitWidth, () => {
                                                                                                                                                 const card = root.card("plain");
                                                                                                                                                 probe.check(root.clickCard("plain") === 0, "a card whose action is gone focuses no window");
                                                                                                                                                 probe.check(card.isRemoving, "and closes");
                                                                                                                                               }], ["the other card", () => !probe.popup("plain") && root.card("other"), () => {
                                                                                                                                                 const card = root.card("other");
                                                                                                                                                 probe.check(root.clickCard("other") === 1, "a card without an action focuses its sender's window");
                                                                                                                                                 probe.check(card.isRemoving, "and closes, too");
                                                                                                                                               }]]
  }
}
