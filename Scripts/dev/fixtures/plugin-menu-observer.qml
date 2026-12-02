import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI

IpcHandler {
  id: root
  target: "menuFixture"
  property var panelAtClose: null

  function quit(): void {
    Qt.quit();
  }

  function bar(output, index) {
    return BarService.lookupWidget("plugin:menu-fixture", output, "center", index);
  }

  function main() {
    return Service.getPluginAPI("menu-fixture")?.mainInstance;
  }

  function view(output, site) {
    return site === "bar" ? bar(output, 0) : main()?.views[site];
  }

  function edge(output: string, position: string): bool {
    return Settings.setScreenOverride(output, "position", position);
  }

  function mode(output: string, site: string, anchor: string, content: bool, large: bool): void {
    const item = view(output, site);
    item.anchorMode = anchor;
    item.contentOnly = content;
    item.largeMenu = large;
  }

  function enableIconForms(output: string): void {
    // Keep the icon test independent of installed plugin/icon sets.
    IconRegistry.register("menu-icon-fixture", {
                            icons: {
                              calendar: {
                                codepoint: "43"
                              },
                              search: {
                                codepoint: "53"
                              }
                            }
                          }, Quickshell.shellDir, null);
    bar(output, 0).iconForms = true;
  }

  function renderedIcon(item): var {
    if (!item.visible || item.opacity === 0)
      return null;
    const entry = item._resolved;
    if (entry)
      return entry.type === "svg" ? ["svg", String(entry.source).split("/").pop(), item.maskImage?.imageState] : [entry.char, entry.fontFamily];
    for (const child of item.children || []) {
      const icon = renderedIcon(child);
      if (icon)
        return icon;
    }
    return null;
  }

  function icons(output: string): string {
    const popup = PanelService.popupMenuWindows[output];
    const result = {};
    const menu = popup?.popupContentItem?.contentItem;
    if (popup?.visible && menu?.visible)
      renderedRows(menu, result, true);
    return JSON.stringify(result);
  }

  function panel(from: string, to: string): bool {
    return bar(from, 0).pluginApi.openPanel(Quickshell.screens.find(s => s.name === to));
  }

  function closePanel(from: string, to: string): bool {
    return bar(from, 0).pluginApi.closePanel(Quickshell.screens.find(s => s.name === to));
  }

  function controlCenter(output: string): void {
    const screen = Quickshell.screens.find(s => s.name === output);
    PanelService.getPanel("controlCenterPanel", screen, false).toggle();
  }

  function closePopup(output: string): bool {
    return PanelService.popupMenuWindows[output]?.close() ?? false;
  }

  function armPanelGear(output: string, closeSource: bool): void {
    const item = view(output, "panel");
    item.panelGear.closeSource = closeSource;
    const panel = PanelService.openedPanel;
    panelAtClose = null;
    function closing() {
      if (!panel.isClosing)
        return;
      panel.isClosingChanged.disconnect(closing);
      root.panelAtClose = root.presentedEditor(output);
    }
    panel.isClosingChanged.connect(closing);
  }

  function requestPanelSettings(output: string): bool {
    // An existing modal covers the source gear. Exercise the same plugin
    // handler without bypassing the view API or the popup's close admission.
    return view(output, "panel").requestPanelSettings(true);
  }

  function presentedEditor(output): var {
    const popup = PanelService.popupMenuWindows[output];
    const dialog = popup?.popupContentItem;
    return popup?.visible && popup.hasDialog && dialog?.opened && dialog.loadedPage() ? {
                                                                                          plugin: dialog.currentPlugin?.id,
                                                                                          instance: dialog.isInstance
                                                                                        } : null;
  }

  function findButton(item, label): var {
    if (!item?.visible)
      return null;
    if (item.text === label && item.enabled && rect(item))
      return item;
    for (const child of item.children) {
      const button = findButton(child, label);
      if (button)
        return button;
    }
    return null;
  }

  function closeSourceState(output: string): string {
    const popup = PanelService.popupMenuWindows[output];
    const dialog = popup?.hasDialog ? popup.popupContentItem : null;
    const item = view(output, "panel");
    const panel = PanelService.openedPanel;
    const panelActive = panel?.screen?.name === output && panel.currentPluginId === "menu-fixture";
    const discardPending = dialog?.discardPending ?? false;
    const overlay = dialog?.contentItem?.parent?.parent;
    const gear = panelActive ? item?.panelGear : null;
    const edit = findButton(dialog?.loadedPage(), "Toggle fixture draft");
    const cancel = discardPending ? findButton(overlay, I18n.tr("common.cancel")) : null;
    return JSON.stringify({
                            ready: !!bar(output, 0)?.pluginApi?.settingsReady,
                            gear: rect(gear),
                            gearHovered: gear?.hovered ?? false,
                            gearGestures: main()?.panelGearGestures,
                            admitted: main()?.panelGearAdmitted,
                            panelOpen: panelActive && panel.isPanelOpen,
                            panelSettled: panelActive && panel.isPanelVisible && !panel.isClosing && !panel.openWatchdogActive,
                            editor: presentedEditor(output),
                            atClose: panelAtClose,
                            dirty: dialog?.dirty ?? false,
                            discardPending,
                            edit: rect(edit),
                            editHovered: edit?.hovered ?? false,
                            cancel: rect(cancel),
                            cancelHovered: cancel?.hovered ?? false
                          });
  }

  function reload(): void {
    Service.reloadPlugin("menu-fixture");
  }

  function hideBar(output: string): bool {
    Settings.data.bar.monitors = [output];
    return true;
  }

  function panelsWithoutBar(allow: bool): void {
    Settings.data.general.allowPanelsOnScreenWithoutBar = allow;
  }

  function rect(item): var {
    if (!item || !item.visible || item.width <= 0 || item.height <= 0)
      return null;
    const pos = item.mapToGlobal(0, 0);
    return [pos.x, pos.y, item.width, item.height];
  }

  function renderedRows(item, result, iconsOnly): void {
    if (!item || !item.visible)
      return;
    if ("modelData" in item && item.modelData && (item.modelData.label || item.modelData.text) && rect(item)) {
      if (iconsOnly) {
        if (item.modelData.label?.startsWith("Icon "))
          result[item.modelData.label] = renderedIcon(item);
      } else {
        result.push({
                      label: item.modelData.label || item.modelData.text,
                      rect: rect(item),
                      enabled: item.modelData.enabled !== false,
                      checked: item.modelData.checked ?? null
                    });
      }
      return;
    }
    for (const child of item.children || [])
      renderedRows(child, result, iconsOnly);
  }

  function state(output: string, other: string, site: string): string {
    const clock = BarService.lookupWidget("Clock", output, "left", 0);
    const widget = view(output, site);
    const sibling = bar(other, 0);
    const popup = PanelService.popupMenuWindows[output];
    const content = popup?.popupContentItem;
    const dialog = popup?.hasDialog ? content : null;
    const screen = Quickshell.screens.find(s => s.name === output);
    const cc = PanelService.getPanel("controlCenterPanel", screen, false);
    const panel = PanelService.openedPanel;
    const rows = [];
    if (popup?.visible && content?.visible && !popup.hasDialog)
      renderedRows(content.contentItem, rows, false);
    const area = widget?.layout?.workArea;
    return JSON.stringify({
                            clock: rect(clock),
                            widget: rect(widget?.gestureArea),
                            tile: rect(widget?.tile),
                            edge: widget?.layout?.barPosition,
                            workArea: area ? [area.x, area.y, area.width, area.height] : null,
                            menu: rect(content?.contentItem),
                            settingsLabel: I18n.tr("actions.widget-settings"),
                            shared: !!widget?.pluginApi && widget.pluginApi === sibling?.pluginApi,
                            ready: widget?.pluginApi?.settingsReady ?? false,
                            gearGestures: widget?.gearGestures,
                            gestures: widget?.gestures,
                            gesture: widget?.lastGesture ? [widget.lastGesture.x, widget.lastGesture.y] : null,
                            builds: widget?.builds,
                            selections: widget?.selections,
                            selected: widget?.selected,
                            closedAtDispatch: widget?.closedAtDispatch,
                            dispatches: main()?.dispatches,
                            ccVisible: cc?.visible ?? false,
                            panelSettled: panel?.screen === screen && panel.isPanelVisible && !panel.isClosing && !panel.openWatchdogActive,
                            legacyHost: !!PanelService.getPopupMenuWindow(screen),
                            trayLoaded: !!popup?.trayMenuLoader?.item,
                            dialogState: dialog ? [String(dialog), dialog.visible, !!dialog._editor, !!dialog.settingsPage] : null,
                            editor: dialog?.visible && dialog?._editor && dialog?.settingsPage ? {
                                                                                                   plugin: dialog.currentPlugin?.id,
                                                                                                   instance: dialog.isInstance,
                                                                                                   target: dialog.currentInstanceApi === widget?.pluginApi,
                                                                                                   desktopOwner: DesktopWidgetRegistry.currentSettingsDialog === dialog
                                                                                                 } : null,
                            popup: popup?.visible ?? false,
                            otherPopup: PanelService.popupMenuWindows[other]?.visible ?? false,
                            rows
                          });
  }
}
