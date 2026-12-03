import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.About
import qs.Services.UI

PanelWindow {
  id: root
  screen: Quickshell.screens[0] ?? null
  anchors.top: true
  anchors.left: true
  WlrLayershell.namespace: "feedback-about-fixture"
  WlrLayershell.layer: WlrLayer.Overlay
  WlrLayershell.exclusionMode: ExclusionMode.Ignore
  implicitWidth: 680
  implicitHeight: 550

  property int legacyNotices: 0
  property int mockNotices: 0

  function copyNotice(): string {
    return I18n.tr("panels.about.info-copied");
  }

  function findCopy(item): Item {
    if (item.objectName === "feedbackFixtureCopy")
      return item;
    for (const child of item.children) {
      const button = findCopy(child);
      if (button)
        return button;
    }
    return null;
  }

  QtObject {
    id: mockHost
    function showToast(item, request): bool {
      if (item !== page.item || request.kind !== "notice" || request.title !== I18n.tr("panels.about.title") || request.description !== root.copyNotice())
        return false;
      root.mockNotices++;
      receipt.text = request.description;
      return true;
    }
    function showTooltip(item, content, options): bool {
      return false;
    }
    function hideTooltip(item): bool {
      return false;
    }
  }

  Loader {
    id: page
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.top: parent.top
    active: Settings.isLoaded
    sourceComponent: VersionSubTab {
      // FEEDBACK_FIXTURE_HOST
    }
  }

  Text {
    id: receipt
    anchors.left: parent.left
    anchors.bottom: parent.bottom
    visible: text !== ""
  }

  Connections {
    target: ToastService
    function onNotify(title, description) {
      if (title === I18n.tr("panels.about.title") && description === root.copyNotice())
        root.legacyNotices++;
    }
  }

  IpcHandler {
    target: "feedbackFixture"
    function readback(): string {
      const tab = page.item as VersionSubTab;
      const button = tab && !tab.systemInfoLoading && tab.opacity >= 0.99 ? root.findCopy(tab) : null;
      const ready = button?.visible && button?.enabled && button.width > 0 && button.height > 0;
      const point = ready ? button.mapToGlobal(0, 0) : null;
      return JSON.stringify({
                              copyRect: point ? [point.x, point.y, button.width, button.height] : null,
                              legacyAboutNotices: root.legacyNotices,
                              hostAboutNotices: root.mockNotices,
                              mockAboutToast: receipt.visible ? receipt.text : "",
                              copyNotice: root.copyNotice()
                            });
    }

    function quit(): void {
      Qt.quit();
    }
  }
}
