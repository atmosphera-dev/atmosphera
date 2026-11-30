import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Modules.Bar.Extras
import qs.Modules.Panels.Settings.Tabs.Plugins
import qs.Portals
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

Item {
  id: probe
  readonly property string url: "file://" + Quickshell.env("GEN_CATALOG")
  readonly property string key: Registry.generateCompositeKey("generation-probe", url)
  readonly property var screen: Quickshell.screens[0]
  property var last: null
  property string lastNotice: ""
  Connections {
    target: ToastService
    function onNotify(title, description, icon, type) {
      if (title === I18n.tr("panels.plugins.title") && type === "notice")
        probe.lastNotice = description;
    }
  }
  InstalledSubTab {
    id: installed
    width: 800
    height: 600
  }
  readonly property int placementIndex: Settings.isLoaded ? Settings.data.bar.widgets.right.findIndex(w => w.id === "plugin:" + key) : -1
  PanelWindow {
    visible: Quickshell.env("GEN_HOST_WIDGET") === "1" && probe.placementIndex >= 0
    implicitWidth: 420
    implicitHeight: 90
    anchors.bottom: true
    screen: probe.screen
    Loader {
      active: Quickshell.env("GEN_HOST_WIDGET") === "1" && probe.placementIndex >= 0 && !!probe.screen
      sourceComponent: BarWidgetLoader {
        widgetId: "plugin:" + probe.key
        widgetScreen: probe.screen
        widgetProps: ({
                        section: "right",
                        sectionWidgetIndex: probe.placementIndex
                      })
      }
    }
  }
  function search(item, callback) {
    if (!item)
      return null;
    if (callback(item))
      return item;
    for (const child of item.children || []) {
      const found = search(child, callback);
      if (found)
        return found;
    }
    return null;
  }
  function widget() {
    return BarService.getAllWidgetInstances("plugin:" + key)[0] || null;
  }
  function panels() {
    return [1, 2].map(i => PanelService.getPanel("pluginPanel" + i, screen));
  }
  function panel() {
    return panels().find(p => p?.currentPluginId === key)?.pluginInstance || null;
  }
  function popup() {
    return PanelService.getPopupMenuWindow(screen)?.popupContentItem || null;
  }
  function page() {
    return popup()?.settingsPage || null;
  }
  function label(item) {
    return search(item, x => x.objectName === "generation-label")?.text || null;
  }
  function obj(item) {
    return item ? {
                    label: label(item),
                    id: item.probeId,
                    visible: item.visible,
                    mode: item.probeMode
                  } : null;
  }
  function snapshot() {
    const m = Registry.getPluginManifest(key);
    const a = Service.availablePlugins.find(p => p.id === "generation-probe" && p.source.url === probe.url);
    const check = search(installed, x => x.text === "Check for updates" || x.text === "Checking for updates…" || x.isChecking !== undefined);
    const rollback = search(installed, x => x.objectName === "plugin-rollback-" + key);
    const loadError = search(installed, x => x.objectName === "plugin-load-error-" + key);
    const checkResult = search(installed, x => x.objectName === "plugin-update-check-result");
    return JSON.stringify({
                            last,
                            lastNotice,
                            key,
                            version: m?.version || null,
                            enabled: Registry.isPluginEnabled(key),
                            rollback: rollback?.visible ? rollback.text : null,
                            loadError: loadError?.visible ? loadError.text : null,
                            checkResult: checkResult?.visible ? checkResult.text : null,
                            loaded: Service.isPluginLoaded(key),
                            catalog: a?.version || null,
                            update: Service.pluginUpdates[key] || null,
                            switching: !!Service._pluginReplacements[key],
                            fetching: Object.keys(Service.activeFetches),
                            button: check ? [check.text, check.isChecking, check.enabled] : null,
                            popup: !!popup(),
                            page: obj(page()),
                            instance: popup()?.isInstance || false,
                            busy: popup()?.busy || false,
                            widget: obj(widget()),
                            panel: obj(panel()),
                            panelIds: panels().map(p => p?.currentPluginId),
                            picker: FileChooserClient._operations.length,
                            backend: Object.keys(FileChooserPortal.activeRequests).length,
                            retiring: !!Service._retiringPlugins[key],
                            ready: Service.pluginsFullyLoaded && !!PanelService.getPopupMenuWindow(screen),
                            placements: Settings.data?.bar?.widgets?.right?.filter(w => w.id === "plugin:" + key).map(w => w.settings || w) || []
                          });
  }
  function report(name, a, b, c) {
    last = [name, a, b, c];
    console.log("GEN callback " + JSON.stringify(last));
  }
  IpcHandler {
    target: "generation"
    function snapshot(): string {
      return probe.snapshot();
    }
    function action(name: string): string {
      const m = Registry.getPluginManifest(probe.key);
      const a = Service.availablePlugins.find(p => p.id === "generation-probe" && p.source.url === probe.url);
      switch (name) {
      case "source":
        Registry.addPluginSource("Fixture", probe.url);
        break;
      case "refresh":
        Service.refreshAvailablePlugins();
        break;
      case "invalid-source":
        Registry.pluginSources = Registry.pluginSources.concat([
                                                                 {
                                                                   name: "Missing URL"
                                                                 }
                                                               ]);
        break;
      case "remove-invalid-source":
        Registry.pluginSources = Registry.pluginSources.filter(source => source.name !== "Missing URL");
        break;
      case "check":
      {
        const b = probe.search(installed, x => x.isChecking !== undefined);
        if (!b || !b.enabled)
          return "button unavailable";
        b.clicked();
        break;
      }
      case "rollback":
      {
        const b = probe.search(installed, x => x.objectName === "plugin-rollback-" + probe.key);
        if (!b || !b.visible || !b.enabled)
          return "button unavailable";
        b.clicked();
        break;
      }
      case "local-only":
      {
        for (const source of Registry.getEnabledSources()) {
          if (source.url !== probe.url)
            Registry.setSourceEnabled(source.url, false);
        }
        break;
      }
      case "install":
        Service.installPlugin(a, false, (x, y, z) => probe.report("install", x, y, z));
        break;
      case "enable":
        Service.enablePlugin(probe.key, true);
        break;
      case "place":
      {
        const c = Service.createBarWidgetInsertion("plugin:" + probe.key, "right");
        if (c)
          c.submit(r => probe.report("place", r));
        break;
      }
      case "uninstall":
        Service.uninstallPlugin(probe.key, (x, y, z) => probe.report("uninstall", x, y, z));
        break;
      case "update":
        Service.updatePlugin(probe.key, (x, y, z) => probe.report("update", x, y, z));
        break;
      case "reload":
        Service.reloadPlugin(probe.key, (x, y, z) => probe.report("reload", x, y, z));
        break;
      case "remote-reload":
      {
        const pluginState = Registry.pluginStates[probe.key];
        const sourceUrl = pluginState.sourceUrl;
        // A Git source is intentionally unavailable. Reload must not fetch it.
        pluginState.sourceUrl = Quickshell.env("GEN_CATALOG") + "/unavailable.git";
        Service.reloadPlugin(probe.key, result => {
          pluginState.sourceUrl = sourceUrl;
          probe.report("remote-reload", result);
        });
        break;
      }
      case "global":
        BarService.openPluginSettings(probe.screen, m);
        break;
      case "instance":
      {
        const n = Settings.data.bar.widgets.right.findIndex(w => w.id === "plugin:" + probe.key);
        if (n < 0)
          return "no placement";
        const win = PanelService.getPopupMenuWindow(probe.screen);
        const d = popupFactory.createObject(win.dialogParent, {
                                              screen: probe.screen
                                            });
        if (!win.showDialog(d, win.requestPresentation())) {
          d.destroy();
          return "popup refused";
        }
        d.presentationClosed.connect(() => d.destroy());
        d.openInstanceSettings(m, PluginInstances.apiFor(probe.key, {
                                                           kind: "bar",
                                                           list: "global",
                                                           section: "right",
                                                           index: n
                                                         }), "settings");
        break;
      }
      case "save":
        probe.page().probeSave = "kept-instance";
        probe.popup().applySettings();
        break;
      case "close":
      {
        const p = probe.popup();
        if (!p)
          return "no popup";
        return JSON.stringify({
                                busy: p.busy,
                                dirty: p.dirty,
                                closed: p.requestClose()
                              });
      }
      case "close-fixture":
      {
        const p = probe.popup();
        if (p && !p.busy)
          p.confirmDiscard();
        break;
      }
      case "panel":
      case "panel-close":
      {
        const w = probe.widget();
        if (!w)
          return "no widget";
        const api = PluginInstances.apiFor(probe.key, {
                                             kind: "bar",
                                             list: "global",
                                             section: "right",
                                             index: probe.placementIndex
                                           });
        return String(name === "panel" ? api.openPanel(probe.screen, w) : api.closePanel(probe.screen));
      }
      case "legacy":
        probe.page().openChooser("legacy");
        break;
      case "portal":
        probe.page().openChooser("portal");
        break;
      case "cancel-portal":
        probe.page().cancelPortal();
        break;
      case "cancel-backend":
        Object.values(FileChooserPortal.activeRequests)[0]?.request.cancel();
        break;
      case "quit":
        Qt.callLater(() => Qt.quit());
        break;
      default:
        return "unknown";
      }
      return "ok";
    }
  }
  Component {
    id: popupFactory
    NPluginSettingsPopup {}
  }
}
