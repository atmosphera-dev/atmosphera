import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI

PanelWindow {
  id: root
  screen: Quickshell.screens[0] ?? null
  anchors.top: true
  anchors.left: true
  WlrLayershell.exclusionMode: ExclusionMode.Ignore
  implicitWidth: 400
  implicitHeight: 180
  visible: true
  color: "transparent"
  readonly property string key: "feedback-fixture"
  property var nativeView: null
  property int legacyIslandNotices: 0
  property bool pendingTipCreated: false
  property bool pendingTipRendered: false
  property var pendingTip: null
  readonly property var gridRows: [["Air quality index", "12"], ["Humidity", "45%"]]

  function feedback(item): var {
    for (let node = item; node; node = node.parent) {
      if (node._pluginPresentation)
        return node._pluginPresentation.feedback;
    }
    return null;
  }

  function snapshot(view): var {
    const point = view?.mapToGlobal(0, 0);
    const tip = feedback(nativeView)?.tip;
    return {
      rect: point ? [point.x, point.y, view.width, view.height] : null,
      entered: view?.entered ?? 0,
      clicked: view?.clicked ?? 0,
      sharedApi: !!view?.pluginApi && view.pluginApi === nativeView?.pluginApi,
      ready: Settings.isLoaded && root.nativeView?.visible,
      islandTip: mockTip.visible ? mockTip.text : "",
      islandToast: mockToast.visible ? mockToast.text : "",
      nativeTip: TooltipService.activeTooltip?.targetItem?.parent?.label ?? "",
      hostTip: tip?.visible ? {
                                text: tip.text,
                                rows: tip.rows,
                                side: tip._placementDirection,
                                y: tip.anchorY,
                                w: tip.implicitWidth,
                                h: tip.implicitHeight
                              } : null,
      pendingTipCreated: pendingTipCreated,
      pendingTipRetired: pendingTipCreated && !tip,
      pendingTipRendered: pendingTipRendered,
      legacyIslandNotices: legacyIslandNotices
    };
  }

  Connections {
    target: root.pendingTip
    function onVisibleChanged() {
      if (root.pendingTip?.visible)
        root.pendingTipRendered = true;
    }
  }

  Connections {
    target: BarService
    function onActiveWidgetsChanged() {
      root.nativeView = BarService.lookupWidget("plugin:" + root.key, root.screen?.name ?? "", "center", 0) ?? null;
    }
  }

  Connections {
    target: ToastService
    function onNotify(title) {
      if (title === "Island feedback")
        root.legacyIslandNotices++;
    }
  }

  Item {
    id: island
    anchors.fill: parent
    readonly property var _pluginViewFeedback: QtObject {
      function accepts(api, item): bool {
        return api === root.nativeView?.pluginApi && item === mock.item;
      }
      function showToast(item, request): bool {
        mockToast.text = request.title;
        return true;
      }
      function showTooltip(item, content, options): bool {
        mockTip.text = content;
        return true;
      }
      function hideTooltip(item, anchor, options): bool {
        mockTip.text = "";
        return true;
      }
    }
    Loader {
      id: mock
      anchors.centerIn: parent
      active: !!root.nativeView
      Component.onCompleted: {
        if (active)
          mount();
      }
      onActiveChanged: {
        if (active)
          mount();
      }
      function mount(): void {
        const url = Registry.pluginFileUrl(root.key, "View.qml");
        if (url)
          setSource(url, {
                      pluginApi: Qt.binding(() => root.nativeView?.pluginApi ?? null),
                      screen: root.screen,
                      label: "Island feedback"
                    });
      }
    }
    Text {
      id: mockTip
      anchors.top: mock.bottom
      anchors.horizontalCenter: mock.horizontalCenter
      visible: text !== ""
    }
    Text {
      id: mockToast
      anchors.bottom: mock.top
      anchors.horizontalCenter: mock.horizontalCenter
      visible: text !== ""
    }
  }

  IpcHandler {
    target: "feedbackFixture"
    function readback(): string {
      return JSON.stringify(root.snapshot(mock.item));
    }
    function native(operation: string): bool {
      const item = root.nativeView;
      const api = item?.pluginApi;
      if (!api || typeof api.showTooltip !== "function")
        return false;
      switch (operation) {
      case "grid-before-settings":
      {
        // Re-create the interval after the view mounts but before its async
        // settings overlay opens. The view and revision stay the same.
        const runtime = api.runtime;
        try {
          api.runtime = null;
          return !api.settingsReady && api.showTooltip(item, root.gridRows, {
                                                         delayMs: 0
                                                       });
        } finally {
          api.runtime = runtime;
        }
      }
      case "grid":
        return api.showTooltip(item, root.gridRows, {
                                 delayMs: 0
                               });
      case "wide-grid":
        return api.updateTooltip(item, [["Air quality index from the outdoor station", "12"], ["Humidity", "45%"]]);
      case "stale":
        return api.updateTooltip(item, "wrong", mock.item);
      case "update":
        return api.updateTooltip(item, "<b>Updated</b>\nSecond line");
      case "hide":
        return api.hideTooltip(item, null, {
                                 immediate: true
                               });
      case "pending":
      {
        const admitted = api.showTooltip(item, "Pending", {
                                           delayMs: 60000
                                         });
        root.pendingTip = root.feedback(item)?.tip ?? null;
        root.pendingTipCreated = !!root.pendingTip && !root.pendingTip.visible;
        Settings.data.ui.tooltipsEnabled = false;
        return admitted;
      }
      case "disable":
        Settings.data.ui.tooltipsEnabled = false;
        return true;
      case "enable":
        Settings.data.ui.tooltipsEnabled = true;
        return true;
      case "main":
        return Service.getPluginAPI(root.key).showToast({
                                                          kind: "notice",
                                                          title: "Main feedback",
                                                          durationMs: 1000
                                                        });
      default:
        return false;
      }
    }
    function quit(): void {
      Qt.quit();
    }
  }
}
