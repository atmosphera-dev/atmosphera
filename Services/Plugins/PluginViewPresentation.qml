import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Location
import qs.Services.UI

// Owned by the visual host, never by the cached placement API.
QtObject {
  id: root

  required property Item view
  required property QtObject api
  required property ShellScreen screen
  property bool available: true
  property var placementKey: null
  property string barEdge: "none"
  property rect barRect: Qt.rect(0, 0, 0, 0)
  property point screenOrigin: Qt.point(0, 0)
  property rect workArea: Qt.rect(0, 0, screen?.width ?? 0, screen?.height ?? 0)
  property var extraRows: null
  property var triggerExtra: null
  property var openNativeSettings: null
  property var closeSourcePanel: null

  readonly property PluginViewFeedback feedback: PluginViewFeedback {
    view: root.view
    api: root.api
    screen: root.screen
    generation: root.placementKey
    available: root.available
    side: root.barEdge === "none" ? "auto" : ({
                                                top: "bottom",
                                                bottom: "top",
                                                left: "right",
                                                right: "left"
                                              })[root.barEdge] ?? "auto"
    bounds: root.workArea
  }

  // The native bar adapter has no plugin manifest or settings context.
  readonly property PluginInstanceApi _pluginApi: api as PluginInstanceApi
  readonly property bool canOpenSettings: !!openNativeSettings || !!_pluginApi?.manifest?.entryPoints?.settings

  function contains(item, ancestor): bool {
    if (!ancestor)
      return false;
    for (let candidate = item; candidate; candidate = candidate.parent) {
      if (candidate === ancestor)
        return true;
    }
    return false;
  }

  function ownsVisibleItem(requester, item): bool {
    return available && !!screen && !!api && api === requester && !!view?.visible && !!item?.visible && contains(item, view);
  }

  function accepts(requester, item): bool {
    return ownsVisibleItem(requester, item) && (_pluginApi?.settingsContext?.current() ?? true);
  }

  function acceptsShellRequest(requester, item): bool {
    // A mounted revision can request a shell presentation before its Settings overlay is ready.
    return ownsVisibleItem(requester, item) && (requester._feedbackCurrent?.() ?? requester.runtimeContext?.current?.() ?? true);
  }

  function shellRequestCurrent(): var {
    const owner = api;
    return () => !!owner && (owner._feedbackCurrent?.() ?? owner.runtimeContext?.current?.() ?? true);
  }

  function requestShellPanel(item: Item, destination: string, request): bool {
    // SmartPanel's item mapping is relative to the native bar window, not
    // arbitrary popup/desktop/Settings windows.
    const candidate = request.anchor === undefined ? item : request.anchor;
    if (!(candidate instanceof Item) || !candidate.visible || !contains(candidate, view))
      return false;
    return PanelService.requestShellPanel(screen, destination, request.action, barEdge !== "none" ? candidate : null);
  }

  function isShellPanelOpen(item: Item, destination: string): bool {
    return PanelService.isShellPanelOpen(screen, destination);
  }

  function requestLauncher(item: Item, request, onClosed): bool {
    return PanelService.requestLauncher(screen, request, onClosed, shellRequestCurrent());
  }

  function prepareCapture(item: Item, callback): bool {
    return PanelService.prepareCapture(screen, callback, shellRequestCurrent());
  }

  function requestCalendarMonth(item: Item, options, callback, current): bool {
    return CalendarService.requestMonth(item, options, callback, current);
  }

  function openSettings(item: Item, options = null, requestCurrent = null): bool {
    const requester = api;
    if (!accepts(requester, item) || !canOpenSettings)
      return false;
    const popup = PanelService.getPluginPopupMenuWindow(screen);
    if (!popup)
      return false;
    const key = placementKey;
    const host = root;
    const sourceView = view;
    const sourceScreen = screen;
    const current = () => !!host && host.view === sourceView && host.screen === sourceScreen && host.placementKey === key && host.accepts(requester, item) && (!requestCurrent || requestCurrent());
    if (openNativeSettings)
      return openNativeSettings() !== false;
    const closePanel = options?.closeSource === true ? closeSourcePanel : null;
    const onPresented = closePanel ? () => {
      if (current())
        closePanel();
    } : null;
    return BarService.openPluginSettingsIn(popup, sourceScreen, _pluginApi?.manifest, current, onPresented);
  }

  function anchorFor(item, anchor): var {
    if (anchor === undefined)
      return {
        item: item,
        rect: null
      };
    if (anchor instanceof Item)
      return anchor.visible && contains(anchor, view) ? {
                                                          item: anchor,
                                                          rect: null
                                                        } : null;
    if (!anchor || !Number.isFinite(anchor.x) || !Number.isFinite(anchor.y))
      return null;
    const width = anchor.width ?? 0;
    const height = anchor.height ?? 0;
    if (!Number.isFinite(width) || !Number.isFinite(height) || width < 0 || height < 0 || anchor.x < 0 || anchor.y < 0 || anchor.x + width > item.width || anchor.y + height > item.height)
      return null;
    return {
      item: item,
      rect: Qt.rect(anchor.x, anchor.y, width, height)
    };
  }

  function anchorRect(anchor: Item, rect): rect {
    // mapToItem itself does not subscribe to changes in the ancestor chain.
    // Touch live transforms so the popup can discard a now-stale snapshot.
    for (let item = anchor; item; item = item.parent) {
      if (!Number.isFinite(item.x + item.y + item.width + item.height + item.rotation + item.scale))
        return Qt.rect(0, 0, -1, -1);
    }
    const local = rect ?? Qt.rect(0, 0, anchor.width, anchor.height);
    const mapped = anchor.mapToItem(null, local);
    return Qt.rect(mapped.x + screenOrigin.x, mapped.y + screenOrigin.y, mapped.width, mapped.height);
  }

  function snapshot(items): var {
    if (!Array.isArray(items))
      return [];
    const rows = [];
    for (const item of items) {
      if (!item || item.visible === false)
        continue;
      if (item.isSeparator === true) {
        rows.push({
                    isSeparator: true
                  });
        continue;
      }
      if (typeof item.label !== "string" || !["string", "number"].includes(typeof item.id))
        continue;
      const row = {
        pluginId: item.id,
        label: item.label,
        enabled: item.enabled !== false,
        reserveIconSpace: item.reserveIconSpace === true
      };
      // Match NPopupContextMenu's icon contract without retaining a mutable
      // caller-owned descriptor. The shared renderer resolves keys and picks
      // the fallback action icon only when no explicit icon was supplied.
      const icon = item.icon;
      if (icon === null || typeof icon === "string") {
        row.icon = icon;
      } else if (icon && typeof icon === "object") {
        row.icon = {
          type: icon.type,
          char: icon.char,
          fontFamily: icon.fontFamily,
          source: icon.source
        };
      }
      if (typeof item.action === "string")
        row.action = item.action;
      if (typeof item.checked === "boolean")
        row.checked = item.checked;
      rows.push(row);
    }
    return rows;
  }

  function showMenu(item: Item, itemsOrBuilder, onTriggered, options): bool {
    const requester = api;
    const target = anchorFor(item, options?.anchor);
    if (!target || !accepts(requester, item))
      return false;
    const popup = PanelService.getPluginPopupMenuWindow(screen);
    if (!popup || !popup.close())
      return false;
    const generation = popup.requestPresentation();
    const key = placementKey;
    const currentView = view;
    const rows = snapshot(typeof itemsOrBuilder === "function" ? itemsOrBuilder() : itemsOrBuilder);
    if (!accepts(requester, item) || view !== currentView || placementKey !== key || !target.item || !contains(target.item, currentView))
      return false;
    if (options?.kind !== "content") {
      if (extraRows) {
        rows.push(...extraRows);
      } else if (canOpenSettings) {
        // Native bar menus already include Settings without a separator.
        if (!openNativeSettings && rows.length && !rows[rows.length - 1].isSeparator)
          rows.push({
                      isSeparator: true
                    });
        rows.push({
                    label: I18n.tr("actions.widget-settings"),
                    action: "widget-settings"
                  });
      }
    }
    if (!rows.length)
      return false;
    const minWidth = openNativeSettings ? options?._minWidth ?? 120 : 120;
    return popup.showPluginMenu(root, requester, item, target.item, target.rect, rows, generation, minWidth, (action, row) => {
      if (row.pluginId !== undefined) {
        if (typeof onTriggered === "function")
          onTriggered(row.pluginId);
      } else if (root.triggerExtra) {
        root.triggerExtra(action, popup);
      } else if (action === "widget-settings") {
        root.openSettings(item);
      }
    });
  }
}
