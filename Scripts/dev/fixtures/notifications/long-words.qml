import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Toast as Toasts
import qs.Services.UI

// A toast with words that are wider than its card, such as a path or a link.
ShellRoot {
  id: root
  readonly property string title: "T".repeat(120)
  readonly property string description: "short words, then " + "d".repeat(400)
  readonly property var toast: probe.find(toasts.instances[0], item => !!item.item?.toastItem)?.item?.toastItem ?? null

  function label(text) {
    return probe.find(toast, item => item.text === text && "contentWidth" in item);
  }

  function card() {
    return probe.find(toast, item => "border" in item && "radius" in item && item.width > 0);
  }

  // The layout gives the texts their width only when the card is drawn.
  function laidOut(width) {
    return toast?.notificationWidth === width && [title, description].every(text => label(text)?.width > 0 && label(text).width < width);
  }

  function show(density) {
    Settings.data.notifications.density = density;
    ToastService.showNotice(title, description, "", 60000);
  }

  function checkLabels(name) {
    for (const text of [title, description]) {
      const item = label(text);
      const start = item.mapToItem(card(), 0, 0).x;
      probe.check(start >= 0 && start + item.contentWidth <= card().width, `${name}: "${text[0]}" is drawn inside the card`);
    }
  }

  Toasts.ToastOverlay {
    id: toasts
  }

  NotificationProbe {
    id: probe
    steps: [["server", () => probe.serverReady, () => root.show("default")], ["a toast", () => root.laidOut(440), () => {
      root.checkLabels("default");
      Settings.data.notifications.density = "compact";
    }], ["a compact toast", () => root.laidOut(320), () => root.checkLabels("compact")]]
  }
}
