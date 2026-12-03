pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI

Item {
  id: root

  property var origins: ({})
  property var events: []
  property var releaseVeto: null

  Variants {
    model: Quickshell.screens

    PanelWindow {
      id: originWindow

      required property ShellScreen modelData
      screen: modelData
      anchors.bottom: true
      implicitWidth: 80
      implicitHeight: 32
      exclusionMode: ExclusionMode.Ignore
      WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

      Item {
        id: originItem
        anchors.fill: parent
        Component.onCompleted: root.origins[originWindow.modelData.name] = originItem

        Item {
          id: mock
          readonly property var _pluginShellRequests: ({
                                                         accepts: (api, item) => api === root.pluginApi() && item === mock,
                                                         requestShellPanel: root.mockPanel
                                                       })
        }
      }
    }
  }

  function pluginApi(): var {
    // The registry updates its plugin map in place. Read it at probe time.
    return Service.getPluginAPI("m5-fixture");
  }

  function barView(name: string): var {
    return root.pluginApi()?.mainInstance?.bars[name] ?? null;
  }

  function mockPanel(item, destination, request): bool {
    root.record(["mock", destination, request.action]);
    return destination === "battery";
  }

  function record(event): void {
    events = events.concat([event]);
  }

  function output(name): ShellScreen {
    return Quickshell.screens.find(screen => screen.name === name) ?? null;
  }

  function panel(name, display): var {
    return display ? PanelService.getPanel(name, display, false) : null;
  }

  function findCore(item): var {
    if (item?.launcherCoreRef)
      return item.launcherCoreRef;
    for (const child of item?.children ?? []) {
      const core = findCore(child);
      if (core)
        return core;
    }
    return null;
  }

  function inspect(display): var {
    const launcher = root.panel("launcherPanel", display);
    const core = Settings.data.appLauncher.overviewLayer ? PanelService.overlayLauncherCore : root.findCore(launcher);
    const settings = root.panel("settingsPanel", display);
    const battery = root.panel("batteryPanel", display);
    const session = root.panel("sessionMenuPanel", display);
    const bar = root.barView(display.name);
    const origin = root.origins[display.name];
    return {
      name: display.name,
      ready: !!origin?.visible && !!origin?.QsWindow.window?.backingWindowVisible && !!launcher,
      bar: !!bar?.visible && !!bar?.QsWindow.window?.backingWindowVisible,
      launcher: !!core?.isOpen && core.screen === display,
      query: core?.screen === display ? core.searchText : null,
      focused: core?.screen === display && core.m5Focus,
      settings: !!settings?.isPanelOpen,
      settingsClosing: !!settings?.isClosing,
      battery: !!battery?.isPanelOpen && !battery.isClosing,
      anchor: battery?.buttonItem === bar?.fixtureAnchor && !!bar?.fixtureAnchor && battery.useButtonPosition,
      session: !!session?.isPanelOpen && !session.isClosing,
      defaultPosition: !!session && !session.useButtonPosition
    };
  }

  function requestLauncher(name, action, query, prefix, receipt): bool {
    const request = {
      action
    };
    if (query !== "-")
      request.query = query;
    if (prefix !== "-")
      request.matchPrefix = prefix;
    function closed() {
      root.record(["closed", receipt, name]);
    }
    return root.pluginApi().requestLauncher(root.origins[name], request, receipt ? closed : undefined);
  }

  IpcHandler {
    target: "m5Fixture"

    function readback(): string {
      const api = root.pluginApi();
      return JSON.stringify({
                              loaded: Settings.isLoaded && !!api?.mainInstance,
                              methods: ["requestShellPanel", "isShellPanelOpen", "requestLauncher", "prepareCapture"].map(name => typeof api?.[name]),
                              screens: [...Quickshell.screens].map(display => root.inspect(display)),
                              events: root.events
                            });
    }

    function panelIntent(name: string, surface: string, destination: string, action: string, anchor: string): bool {
      const bar = root.barView(name);
      const origin = root.origins[name];
      const item = surface === "bar" ? bar : surface === "mock" ? origin.children[0] : origin;
      const request = {
        action
      };
      if (anchor === "bar")
        request.anchor = bar.fixtureAnchor;
      if (anchor === "foreign")
        request.anchor = origin;
      return (surface === "bar" ? bar.pluginApi : root.pluginApi()).requestShellPanel(item, destination, request);
    }

    function panelOpen(name: string, destination: string): bool {
      return root.pluginApi().isShellPanelOpen(root.origins[name], destination);
    }

    function launcher(name: string, action: string, query: string, prefix: string, receipt: string): bool {
      return root.requestLauncher(name, action, query, prefix, receipt);
    }

    function nativeLauncher(name: string): void {
      PanelService.toggleLauncher(root.output(name));
    }

    function rapid(first: string, last: string): bool {
      const admitted = root.requestLauncher(first, "open", ">cmd m5-old", "-", "old");
      return root.requestLauncher(last, "open", ">cmd m5-new", "-", "new") && admitted;
    }

    function showCapturePanel(name: string): bool {
      const panel = root.panel("settingsPanel", root.output(name));
      return !!panel && panel.open() !== false;
    }

    function veto(on: bool): void {
      if (on && !root.releaseVeto)
        root.releaseVeto = SettingsPanelService.registerEditorPresentation(() => false);
      if (!on && root.releaseVeto) {
        root.releaseVeto();
        root.releaseVeto = null;
      }
    }

    function barless(other: string, allow: bool): void {
      Settings.data.bar.monitors = [other];
      Settings.data.general.allowPanelsOnScreenWithoutBar = allow;
    }

    function capture(name: string): bool {
      const output = root.output(name);
      return root.pluginApi().prepareCapture(root.origins[name], function complete(ready) {
        const settings = root.panel("settingsPanel", output);
        root.record(["capture", name, ready, !!settings?.isPanelOpen, !!settings?.isClosing]);
      });
    }

    function quit(): void {
      Qt.quit();
    }
  }
}
