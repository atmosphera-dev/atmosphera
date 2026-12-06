pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Modules.Panels.Settings.Tabs.Plugins
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

Item {
  id: root

  property var loadedSignals: ({})
  property var requestResult: null
  property string settingsError: ""

  PanelWindow {
    visible: Quickshell.env("NATIVE_LOAD_INSTALLED_UI") === "1"
    anchors.bottom: true
    exclusionMode: ExclusionMode.Ignore
    implicitWidth: 900
    implicitHeight: 600

    Loader {
      id: installed

      anchors.fill: parent
      active: parent.visible
      sourceComponent: InstalledSubTab {}
    }

    NPluginSettingsPopup {
      id: settingsPopup

      onSettingsCompleted: result => root.settingsError = result.error?.code ?? ""
    }
  }

  Connections {
    target: Service

    function onPluginLoaded(key) {
      root.loadedSignals[key] = (root.loadedSignals[key] ?? 0) + 1;
    }
  }

  function errorText(item: Item, key: string): string {
    if (!item)
      return "";
    if (item.objectName === "plugin-load-error-" + key && item.visible)
      return (item as NText)?.text ?? "";
    for (const child of item.children) {
      const text = root.errorText(child, key);
      if (text)
        return text;
    }
    return "";
  }

  function readEntry(key: string): var {
    const row = Service.loadedPlugins[key];
    return {
      serving: row?.serving === true,
      api: !!row?.api,
      owner: !!Service._settingsOwners[key],
      directory: row?.api?.pluginDir ?? "",
      version: Registry.getPluginManifest(key)?.version ?? "",
      runtimeVersion: row?.api?.manifest?.version ?? "",
      canPresent: Service.canPresentPlugin(key),
      main: !!row?.mainInstance,
      sentinel: row?.mainInstance?.sentinel ?? "",
      bar: !!row?.barWidget,
      desktop: !!row?.desktopWidget,
      controlCenter: !!row?.controlCenterWidget,
      provider: !!row?.launcherProvider,
      lock: !!row?.lockScreen,
      signals: root.loadedSignals[key] ?? 0,
      enabled: Registry.isPluginEnabled(key),
      error: Service.getPluginError(key),
      installedText: root.errorText(installed.item, key)
    };
  }

  function storeResult(result: var): void {
    root.requestResult = result;
  }

  function sourceCheckReceipt(verdict) {
    return {
      success: true,
      exitCode: 0,
      stdout: JSON.stringify(verdict)
    };
  }

  function sourceCheckUnits() {
    const hit = {
      file: "lib/Foo.qml",
      line: 5,
      route: "route",
      replacement: "replacement"
    };
    const refused = root.sourceCheckReceipt({
                                              status: "retired-route",
                                              findings: [hit]
                                            });
    const clean = root.sourceCheckReceipt({
                                            status: "accepted"
                                          });
    const malformed = {
      success: true,
      exitCode: 0,
      stdout: '<html>'
    };
    const decode = Service._decodePluginSourceCheck;
    return {
      accepted: decode(clean).status === "accepted",
      retired: JSON.stringify(decode(refused).findings) === JSON.stringify([hit]),
      empty: decode(root.sourceCheckReceipt({
                                              status: "retired-route",
                                              findings: []
                                            })).status === "check-error",
      relative: decode(root.sourceCheckReceipt({
                                                 status: "retired-route",
                                                 findings: [Object.assign({}, hit, {
                                                                            file: "../Foo.qml"
                                                                          })]
                                               })).status === "check-error",
      line: decode(root.sourceCheckReceipt({
                                             status: "retired-route",
                                             findings: [Object.assign({}, hit, {
                                                                        line: 0
                                                                      })]
                                           })).status === "check-error",
      malformed: decode(malformed).status === "check-error",
      ambiguous: decode(root.sourceCheckReceipt({
                                                  status: "accepted",
                                                  findings: [hit]
                                                })).status === "check-error",
      timeout: decode(Object.assign({}, clean, {
                                      success: false,
                                      exitCode: 124
                                    })).status === "check-error",
      unavailable: decode(null).status === "check-error",
      io: decode(root.sourceCheckReceipt({
                                           status: "check-error"
                                         })).status === "check-error"
    };
  }

  function exerciseSourceSettlement(key, supersede) {
    const attempt = {
      settled: false
    };
    const original = {
      sourceCheck: attempt,
      callbacks: [root.storeResult]
    };
    const replacement = {
      sourceCheck: {
        settled: false
      }
    };
    const hit = {
      file: "Legacy.qml",
      line: 5,
      route: "route",
      replacement: "replacement"
    };
    const refused = root.sourceCheckReceipt({
                                              status: "retired-route",
                                              findings: [hit]
                                            });
    root.requestResult = null;
    Service._pluginLoads[key] = supersede ? replacement : original;
    Service._pluginLoadGenerations[key] = Service._pluginLoads[key];
    Service._completePluginSourceCheck(key, original, attempt, refused);
    Service._completePluginSourceCheck(key, original, attempt, {});
    const installed = Service.getPluginError(key);
    const result = {
      settled: attempt.settled,
      done: original.done === true,
      error: installed?.error ?? "",
      replacementIntact: Service._pluginLoads[key] === replacement && Service._pluginLoadGenerations[key] === replacement,
      api: !!Service.getPluginAPI(key)
    };
    Service.clearPluginError(key);
    delete Service._pluginLoads[key];
    delete Service._pluginLoadGenerations[key];
    return result;
  }

  IpcHandler {
    target: "nativeLoadProbe"

    function ready(): string {
      return JSON.stringify({
                              startup: Service.pluginsFullyLoaded,
                              core: !!BarService.getWidgetWithMetadata("Clock")?.instance
                            });
    }

    function read(key: string): string {
      return JSON.stringify(root.readEntry(key));
    }

    function enable(key: string): bool {
      return Service.enablePlugin(key, true);
    }

    function rollback(key: string): bool {
      return Service.rollbackPlugin(key);
    }

    function selectWorkingCopy(key: string, dir: string, owner: string): bool {
      root.requestResult = null;
      return Service.setPluginWorkingCopy(key, dir, owner, root.storeResult);
    }

    function claimReplacement(key: string, owner: string): bool {
      return Service.registerUpdateInterceptor(owner, {
                                                 claim: update => update.pluginId === key,
                                                 updated: event => event.acknowledge()
                                               });
    }

    function openSettings(key: string, caller: string): bool {
      root.settingsError = "";
      const manifest = Registry.getPluginManifest(key);
      if (caller === "runtime")
        return settingsPopup.openPluginSettings(Service.getPluginAPI(key).manifest);
      if (caller === "stale")
        return settingsPopup.openPluginSettings(Object.assign({}, manifest, {
                                                                version: "0.0.1"
                                                              }));
      return settingsPopup.openPluginSettings(manifest);
    }

    function readSettings(): string {
      const page = settingsPopup.loadedPage();
      return JSON.stringify({
                              visible: settingsPopup.visible,
                              label: page?.objectName ?? "",
                              error: root.settingsError
                            });
    }

    function closeSettings(): bool {
      return settingsPopup.requestClose();
    }

    function result(): string {
      return JSON.stringify(root.requestResult);
    }

    function sourceUnits(): string {
      return JSON.stringify(root.sourceCheckUnits());
    }

    function sourceSettlement(supersede: bool): string {
      return JSON.stringify(root.exerciseSourceSettlement("m7b-settlement-unit", supersede));
    }

    function quit(): void {
      Qt.quit();
    }
  }
}
