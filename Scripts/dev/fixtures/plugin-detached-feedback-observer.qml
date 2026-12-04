import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI

Item {
  id: root
  readonly property string key: "m4b-fixture"
  readonly property string providerKey: "plugin:" + key
  readonly property var provider: LauncherProviderRegistry.getProviderInstance(providerKey)
  readonly property ShellScreen output: Quickshell.screens[Quickshell.screens.length - 1] ?? null
  property var coreAtAdmission: null
  property var saved: null

  function findCore(item): var {
    if (item?.launcherCoreRef)
      return item.launcherCoreRef;
    for (const child of (item?.children ?? [])) {
      const core = findCore(child);
      if (core)
        return core;
    }
    return null;
  }

  function actionItem(item): Item {
    if (item?.tooltipText === "M4b row action")
      return item;
    for (const child of (item?.children ?? [])) {
      const action = actionItem(child);
      if (action)
        return action;
    }
    return null;
  }

  function box(item): var {
    if (!item?.visible)
      return null;
    const p = item.mapToGlobal(0, 0);
    return [p.x, p.y, item.width, item.height];
  }

  function core(): var {
    return findCore(PanelService.getPanel("launcherPanel", output));
  }

  function main(): var {
    return Service.getPluginAPI(key)?.mainInstance ?? null;
  }

  function toast(title): var {
    return {
      kind: "notice",
      title,
      durationMs: 1500
    };
  }

  function admittedToast(entry): void {
    if (entry.title.startsWith("M4b "))
      console.log("M4B_ADMIT", JSON.stringify([entry.title, entry.output?.name ?? "", entry.output === output]));
  }

  Connections {
    target: ToastService.host
    function onRequested(entry) {
      root.admittedToast(entry);
    }
  }

  IpcHandler {
    target: "m4bFixture"

    function readback(): string {
      const active = root.core();
      const row = active ? root.actionItem(active) : null;
      const admission = root.provider?.admission;
      const main = root.main();
      return JSON.stringify({
                              settings: Settings.isLoaded,
                              provider: !!root.provider,
                              main: !!main,
                              output: root.output?.name ?? "",
                              launcherOpen: !!active?.isOpen,
                              coreDestroyed: !root.coreAtAdmission,
                              result: active?.results?.[0]?.name ?? "",
                              path: admission?.path ?? "",
                              receipt: !!admission?.receipt,
                              same: admission?.same ?? false,
                              frozen: admission?.frozen ?? false,
                              expired: !!root.saved && Date.now() >= root.saved.issued + 30000,
                              rect: root.box(row),
                              hovered: !!row?.hovering,
                              panel: !!main?.panel.backingWindowVisible && main.panelItem.QsWindow.window === main.panel,
                              floating: !!main?.floating.backingWindowVisible && main.floatingItem.QsWindow.window === main.floating
                            });
    }

    function launch(step: string): bool {
      if (step === "open") {
        root.saved = null;
        root.provider.admission = null;
        PanelService.openLauncher(root.output);
        return true;
      }
      const active = root.core();
      if (!active?.isOpen)
        return false;
      if (step === "search") {
        root.coreAtAdmission = active;
        active.setSearchText(">m4b");
        return true;
      }
      if (step === "activate") {
        active.activate();
        return true;
      }
      return false;
    }

    function saveAdmission(): bool {
      root.saved = root.provider.admission;
      return !!root.saved;
    }

    function clipboard(token: string): void {
      root.provider.releaseClipboard(token);
    }

    function ordinary(): bool {
      return root.saved?.host?.showToast(root.toast("M4b ordinary stale")) ?? true;
    }

    function acquireClosed(): bool {
      return !!root.saved?.host?.deferToast?.();
    }

    function finish(title: string): bool {
      return root.saved?.receipt?.show(root.toast(title)) ?? false;
    }

    function rendererControl(): bool {
      return ToastService.host.show(root.toast("M4b renderer control"), () => true, root.output);
    }

    function replaceProvider(): bool {
      const registry = LauncherProviderRegistry;
      const before = root.provider;
      const component = registry.getProviderComponent(root.providerKey);
      const metadata = registry.getProviderMetadata(root.providerKey);
      return registry.unregisterPluginProvider(root.key) && registry.registerPluginProvider(root.key, component, metadata, before.pluginApi) && !!root.provider && root.provider !== before;
    }

    function detached(kind: string, step: string): bool {
      const main = root.main();
      if (!main)
        return false;
      if (step === "open")
        main.output = root.output;
      return main.operate(kind, step);
    }

    function disable(): void {
      Service.disablePlugin(root.key);
    }

    function quit(): void {
      Qt.quit();
    }
  }
}
