import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Notification as Popups
import qs.Modules.OSD as Osd
import qs.Modules.Toast as Toasts
import qs.Services.Power
import qs.Services.System

ShellRoot {
  id: root
  property int grabs: 0
  readonly property var card: probe.find(popups.instances[0]?.item?.contentItem, item => item.notificationId === probe.popup("alpha")?.id && "swipeOffset" in item)
  readonly property var osd: osds.instances[0]

  function shape(item) {
    return probe.find(item, child => "border" in child && "radius" in child && child.width > 0);
  }

  function near(actual, expected) {
    return Math.abs(actual - expected) < 0.005;
  }

  function surfaces() {
    return {
      notification: [shape(card), probe.find(card, item => "progressWidth" in item)],
      toast: [shape(toast), probe.find(toast, item => "progressWidth" in item)],
      osd: [shape(osd.item.contentItem), null]
    };
  }

  function checkAlpha(expected, name) {
    for (const [surface, parts] of Object.entries(surfaces())) {
      const alphas = [parts[0].color.a, parts[0].border.color.a].concat(parts[1] ? [parts[1].color.a] : []);
      probe.check(alphas.every(alpha => near(alpha, expected)), `${surface} ${name}: ${alphas}`);
    }
  }

  function setOpacity(value) {
    Settings.data.notifications.backgroundOpacity = value;
    Settings.data.osd.backgroundOpacity = value;
  }

  function grab(name) {
    const target = shape(card).parent;
    const accepted = target.grabToImage(image => {
      probe.check(image.saveToFile(Quickshell.env("NOTIFICATION_OUTPUT") + "/" + name + ".ppm"), name + " is captured");
      root.grabs--;
    });
    probe.check(accepted, name + " capture starts");
    if (accepted)
      root.grabs++;
  }

  Popups.Notification {
    id: popups
  }
  Osd.OSD {
    id: osds
  }
  FloatingWindow {
    visible: true
    implicitWidth: 800
    implicitHeight: 400
    Toasts.Toast {
      id: toast
    }
  }

  NotificationProbe {
    id: probe
    steps: [["server", () => probe.serverReady && root.osd, () => {
      Settings.data.general.animationDisabled = true;
      Settings.data.notifications.respectExpireTimeout = true;
      Settings.data.osd.enabledTypes = [0, 1, 2, 3];
      Settings.data.osd.autoHideMs = 60000;
      root.setOpacity(1);
      probe.send({
                   do: "notify",
                   summary: "alpha",
                   body: "Readable text"
                 });
      toast.show("alpha", "text", "", "error", 60000);
      root.osd.startupComplete = true;
      root.osd.showOSD(0);
    }],
      // The card exists before the window it is shown in.
      ["three surfaces", () => root.card?.opacity === 1 && root.card.Window.window?.visible && root.shape(root.card) && root.shape(toast) && root.osd.item && root.shape(root.osd.item.contentItem), () => {
        root.checkAlpha(1, "opaque at 100%");
        root.grab("opaque");
      }], ["the opaque capture", () => root.grabs === 0, () => {
        root.setOpacity(0.5);
        root.checkAlpha(AtmoColor.adaptiveOpacity(0.5), "at 50%");
        root.setOpacity(0);
        root.checkAlpha(0, "clear at 0%");
        root.grab("clear");
      }], ["the clear capture", () => root.grabs === 0, () => {
        PowerProfileService.atmospheraPerformanceMode = true;
        root.checkAlpha(1, "opaque in performance mode");
        PowerProfileService.atmospheraPerformanceMode = false;
        root.checkAlpha(0, "clear again after performance mode");
        probe.check([0, 0.01, 0.4, 1].every(value => AtmoColor.effectiveOpacity(value) === AtmoColor.adaptiveOpacity(value)), "valid values keep the adaptive policy");
        probe.check([undefined, null, NaN, Infinity, -0.1, 1.1, "0", false].every(value => AtmoColor.effectiveOpacity(value) === 1), "missing and invalid values are opaque");
      }]]
  }
}
