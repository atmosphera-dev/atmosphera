import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Notification as Popups
import qs.Modules.OSD as Osd
import qs.Modules.Toast as Toasts
import qs.Services.System
import qs.Services.UI

// A UI scale that makes every surface larger than the output stands in for a
// small output, without changing the session's own.
ShellRoot {
  id: root
  readonly property var output: Quickshell.screens[0]
  readonly property real largeScale: 1.25 * Math.max(output.width / 320, output.height / 280)
  readonly property string action: "an action label that is much longer than a small card is wide"
  readonly property var popupWindow: popups.instances[0]?.item ?? null
  readonly property var osd: osds.instances[0]
  readonly property var toastWindow: probe.find(toasts.instances[0], item => !!item.item?.toastItem)?.item ?? null

  function button(item) {
    return probe.find(item, child => child.text?.toLowerCase() === action && "outlined" in child);
  }

  function shape(item) {
    return probe.find(item, child => "border" in child && "radius" in child && child.width > 0);
  }

  function inside(child, parent) {
    const start = child.mapToItem(parent, 0, 0);
    const end = child.mapToItem(parent, child.width, child.height);
    return child.width > 0 && start.x >= -1 && start.y >= -1 && end.x <= parent.width + 1 && end.y <= parent.height + 1;
  }

  // Right-anchored: how far the painted body reaches from the anchored edge.
  function reach(window, padding) {
    return window.margins.right + window.width - padding;
  }

  function osdText() {
    const found = [];
    const visit = item => {
      if (!item.visible)
        return;
      if (item.text && "pointSize" in item)
        found.push(item);
      for (const child of item.children)
        visit(child);
    };
    visit(osd.item.contentItem);
    return found;
  }

  // The compositor applies a requested size later, and not always in one step.
  function settled(window) {
    return !!window && window.width === window.implicitWidth && window.height === window.implicitHeight;
  }

  function osdShown(type) {
    return settled(osd.item) && osd.currentOSDType === type && osdText().length > 0;
  }

  function checkOsd(name) {
    const window = osd.item;
    probe.check(window.margins.right + window.width <= output.width && window.height <= output.height, name + " fits the output");
    probe.check(inside(shape(window.contentItem), window.contentItem), name + " body is inside its window");
    probe.check(osdText().every(text => inside(text, window.contentItem)), name + " text is inside its window");
  }

  Popups.Notification {
    id: popups
  }
  Toasts.ToastOverlay {
    id: toasts
  }
  Osd.OSD {
    id: osds
  }

  NotificationProbe {
    id: probe
    steps: [["server", () => probe.serverReady && root.osd, () => {
      Settings.data.general.animationDisabled = true;
      Settings.data.notifications.location = "top_right";
      Settings.data.notifications.respectExpireTimeout = true;
      Settings.data.osd.location = "top_right";
      Settings.data.osd.enabledTypes = [0, 1, 2, 3];
      Settings.data.osd.autoHideMs = 60000;
      probe.send({
                   do: "notify",
                   summary: "small",
                   body: "text",
                   actions: [root.action]
                 });
      ToastService.showNotice("toast", "text", "", 60000, root.action, () => {});
      root.osd.startupComplete = true;
      root.osd.showOSD(0);
    }], ["surfaces that fit", () => root.button(root.popupWindow?.contentItem) && root.button(root.toastWindow?.contentItem) && root.osdShown(0), () => {
      probe.check(root.popupWindow.notifWidth === 440 && root.toastWindow.toastItem.notificationWidth === 440, "cards keep their size where they fit");
      probe.check(root.osd.item.implicitWidth === 320 && root.osd.item.implicitHeight === 72, "the OSD keeps its size where it fits");
      Settings.data.general.scaleRatio = root.largeScale;
    }], ["large cards", () => [root.popupWindow, root.toastWindow].every(window => window.width > 600 && root.settled(window)), () => {
      const popup = root.popupWindow;
      const toast = root.toastWindow;
      probe.check(root.reach(popup, popup.shadowPadding) <= root.output.width - popup.barOffsetLeft, "the notification card fits the output");
      probe.check(root.reach(toast, toast.shadowPadding) <= root.output.width - toast.barOffsetLeft, "the toast card fits the output");
      probe.check(root.inside(root.button(popup.contentItem), popup.contentItem), "the notification action is inside the card");
      probe.check(root.inside(root.button(toast.contentItem), toast.contentItem), "the toast action is inside the card");
    }], ["a large OSD", () => root.osdShown(0), () => {
      root.checkOsd("horizontal OSD");
      Settings.data.osd.location = "right";
    }], ["a tall OSD", () => root.osdShown(0) && root.osd.item.height > root.osd.item.width, () => {
        root.checkOsd("vertical OSD");
        root.osd.lastLockKeyChanged = "SCROLL OFF";
        root.osd.showOSD(3);
      }], ["a tall lock key OSD", () => root.osdShown(3) && root.osdText().length >= 10, () => root.checkOsd("vertical lock key OSD")]]
      }
      }
