import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Modules.Panels.Settings
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

PanelWindow {
  id: root
  screen: Quickshell.screens[0] ?? null
  anchors.top: true
  anchors.left: true
  WlrLayershell.exclusionMode: ExclusionMode.Ignore
  WlrLayershell.namespace: "feedback-fixture"
  WlrLayershell.layer: comboHost.visible ? WlrLayer.Overlay : WlrLayer.Top
  implicitWidth: 400
  implicitHeight: comboHost.visible ? 540 : 180
  visible: true
  color: "transparent"
  readonly property string key: "feedback-fixture"
  property var nativeView: null
  property int legacyIslandNotices: 0
  property var comboLease: null
  property var launcherScreen: Quickshell.screens[Quickshell.screens.length - 1] ?? null
  property var observedLauncher: null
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

  function controlCenter(): var {
    return PanelService.getPanel("controlCenterPanel", root.screen);
  }

  function findKeepAwake(item): Item {
    return findControl(item, "tooltipText", I18n.tr("tooltips.keep-awake"));
  }

  function findControl(item, propertyName, label): Item {
    if (!item || item.visible === false)
      return null;
    if (item[propertyName] === label)
      return item;
    for (const child of (item.children ?? [])) {
      const button = findControl(child, propertyName, label);
      if (button)
        return button;
    }
    return null;
  }

  function comboPopup(): var {
    return findControl(combo, "wheelEnabled", false)?.popup;
  }

  function launcher(): var {
    const panel = PanelService.getPanel("launcherPanel", launcherScreen);
    return findLauncher(panel);
  }

  function findLauncher(item): var {
    if (item?.launcherCoreRef)
      return item.launcherCoreRef;
    for (const child of (item?.children ?? [])) {
      const core = findLauncher(child);
      if (core)
        return core;
    }
    return null;
  }

  function rect(item): var {
    if (!item || item.width <= 0 || item.height <= 0)
      return null;
    const position = item.mapToGlobal(0, 0);
    return [position.x, position.y, item.width, item.height];
  }

  function snapshot(view): var {
    const point = view?.mapToGlobal(0, 0);
    const tip = feedback(nativeView)?.tip;
    const pill = BarService.lookupWidget("KeepAwake", root.screen?.name ?? "", "right", 0);
    const pillPoint = pill?.mapToGlobal(0, 0);
    const pillTip = feedback(pill)?.tip;
    const cc = controlCenter();
    const ccButton = findKeepAwake(cc);
    const ccPoint = ccButton?.mapToGlobal(0, 0);
    const ccTip = cc?.panelFeedback?.tip;
    const settings = PanelService.getPanel("settingsPanel", root.screen);
    const settingsActive = !!settings?.keyboardActive;
    const closeButton = settingsActive ? findControl(settings, "tooltipText", I18n.tr("common.close")) : null;
    const settingsTip = settings?.panelFeedback?.tip;
    const popup = comboPopup();
    const clear = findControl(popup?.contentItem, "tooltipText", I18n.tr("common.clear"));
    const lease = clear?.tooltipApi ?? comboLease;
    const legacyClear = TooltipService.activeTooltip;
    const core = launcher();
    const action = core?.isOpen && core.resultsReady ? findControl(core, "tooltipText", "Fixture result action") : null;
    return {
      rect: point ? [point.x, point.y, view.width, view.height] : null,
      entered: view?.entered ?? 0,
      clicked: view?.clicked ?? 0,
      sharedApi: !!view?.pluginApi && view.pluginApi === nativeView?.pluginApi,
      ready: Settings.isLoaded && root.nativeView?.visible,
      islandTip: mockTip.visible ? mockTip.text : "",
      islandToast: mockToast.visible ? mockToast.text : "",
      nativeTip: TooltipService.activeTooltip?.targetItem?.parent?.label ?? "",
      legacyTipVisible: !!TooltipService.activeTooltip?.visible,
      pillRect: pillPoint ? [pillPoint.x, pillPoint.y, pill.width, pill.height] : null,
      pillTip: pillTip?.visible ? [pillTip.text, pillTip._placementDirection] : null,
      ccRect: cc?.keyboardActive && ccPoint ? [ccPoint.x, ccPoint.y, ccButton.width, ccButton.height] : null,
      ccTip: ccTip?.visible && ccTip.targetItem === ccButton ? ccTip.text : "",
      settingsActive: settingsActive,
      settingsCloseRect: rect(closeButton),
      settingsCloseTip: !!settingsTip?.visible && settingsTip.targetItem === closeButton,
      comboTriggerRect: comboHost.visible ? rect(combo) : null,
      comboOpened: !!popup?.opened,
      comboRect: popup?.opened ? rect(clear) : null,
      comboHovered: !!clear?.hovering,
      comboLegacyTip: legacyClear?.visible && legacyClear.targetItem === clear ? legacyClear.text : "",
      comboOriginCurrent: !!comboHost._pluginViewFeedback?.current,
      comboOwnerStatus: comboOwner.status,
      comboPending: !!lease?.tip,
      comboTip: lease?.tip?.visible ? lease.tip.text : "",
      clearText: I18n.tr("common.clear"),
      actionRect: rect(action),
      actionHovered: !!action?.hovering,
      launcherMode: core?.isOpen ? core.layoutMode : "",
      launcherScreen: launcherScreen?.name ?? "",
      calculatorReady: !!core?.isOpen && core.results?.[0]?.name === "5",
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

  Item {
    id: comboHost
    anchors.fill: parent
    visible: false
    readonly property var _pluginViewFeedback: comboOwner.item
    Loader {
      id: comboOwner
    }
    NSearchableComboBox {
      id: combo
      x: 48
      y: 48
      width: 285
      height: 44
      model: ListModel {
        ListElement {
          name: "Fixture"
        }
      }
    }
  }

  Connections {
    target: root.observedLauncher
    function onIsOpenChanged() {
      if (!root.observedLauncher.isOpen)
        console.log("FEEDBACK_LAUNCHER_CLOSED", root.launcherScreen.name);
    }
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
    function onNotify(title, description) {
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
    function openGeneral(): void {
      Qt.callLater(() => SettingsPanelService.openToTab(SettingsPanel.Tab.General, -1, root.screen));
    }
    function cc(operation: string): bool {
      const panel = root.controlCenter();
      if (!panel)
        return false;
      switch (operation) {
      case "open":
        panel.open(null, null);
        return true;
      case "close":
        panel.close();
        return true;
      case "foreign":
        return panel.panelFeedback.showTooltip(mock.item, "Wrong requester", {
                                                 anchor: root.findKeepAwake(panel)
                                               });
      default:
        return false;
      }
    }
    function comboCase(operation: string): string {
      switch (operation) {
      case "mount":
        comboHost.visible = true;
        return "true";
      case "host":
        if ("tooltipApi" in combo) {
          comboOwner.setSource("PluginFeedbackComboLease.qml", {
                                 view: comboHost,
                                 screen: root.screen
                               });
          if (!comboHost._pluginViewFeedback?.current)
            return "combo owner did not become current, loader status " + comboOwner.status;
          combo.tooltipApi = comboHost._pluginViewFeedback.facade;
        }
        return "true";
      case "search":
      {
        const popup = root.comboPopup();
        if (!popup?.opened)
          return "combo popup is not open";
        combo.searchText = "Fixture";
        return "true";
      }
      case "close":
      {
        const popup = root.comboPopup();
        root.comboLease = root.findControl(popup?.contentItem, "tooltipText", I18n.tr("common.clear"))?.tooltipApi ?? null;
        popup.close();
        return "true";
      }
      case "unmount":
        comboHost.visible = false;
        if ("tooltipApi" in combo)
          combo.tooltipApi = null;
        comboOwner.source = "";
        root.comboLease = null;
        return "true";
      default:
        return "unexpected combo operation";
      }
    }
    function selectRefresh(query: string): bool {
      const core = root.launcher();
      if (!core?.openReady)
        return false;
      core.setSearchText(query);
      const index = core.results.findIndex(row => row.id === "refresh-fixture");
      if (index < 0)
        return false;
      core.selectedIndex = index;
      return true;
    }

    function launch(operation: string): bool {
      if (operation === "open") {
        PanelService.openLauncher(root.launcherScreen);
        return true;
      }
      const core = root.launcher();
      if (operation === "retired") {
        const host = LauncherProviderRegistry.getProviderInstance("plugin:" + root.key)?.lastHost;
        if (!host)
          return true;
        const request = {
          kind: "notice",
          title: "Retired feedback"
        };
        const first = host.showToast(request);
        const second = host.showToast(request);
        return first || second;
      }
      if (!core?.isOpen)
        return false;
      if (operation === "close")
        core.close();
      else if (operation === "activate") {
        root.observedLauncher = core;
        core.activate();
      } else if (operation === "prior")
        return ToastService.host.show({
                                        kind: "notice",
                                        title: "Prior feedback",
                                        durationMs: 1800
                                      }, () => true);
      else
        core.setSearchText(operation === "calculator" ? "2+3" : ">feedback " + operation);
      return true;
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
