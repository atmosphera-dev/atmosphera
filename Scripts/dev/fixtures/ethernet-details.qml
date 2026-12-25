import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.MainScreen
import qs.Scripts.dev.fixtures
import qs.Services.Networking
import qs.Services.UI

// Two wired interfaces in the real panel. Buttons and addresses are used through
// their own click signals; what counts is the text on screen and what is copied.
ShellRoot {
  id: root

  readonly property var output: Quickshell.screens[0] ?? null
  readonly property var first: ["eth0", "02:00:00:00:00:01", "198.18.0.1"]
  readonly property var second: ["eth1", "02:00:00:00:00:02", "198.18.0.2"]
  readonly property var secondOffline: ["eth1", "02:00:00:00:00:02"]

  SettingsBootstrap {}

  Loader {
    id: shell
    active: Settings.isLoaded
    sourceComponent: AllScreens {}
    onLoaded: root.begin()
  }

  FixtureSteps {
    id: steps
  }

  FileView {
    id: copied
    path: Quickshell.env("COPIED")
    blockLoading: true
    printErrors: false
  }

  function device(path: string, identity: var, connected: bool): var {
    return {
      path: path,
      ready: true,
      deviceType: 1,
      nmState: connected ? 100 : 30,
      connected: connected,
      ifname: identity[0],
      connectionName: "Wired " + identity[0] // So the row's title is never an address.
      ,
      hwAddr: identity[1],
      ipv4: connected ? identity[2] : ""
    };
  }

  function plug(secondConnected: bool): void {
    NmState.devices = {
      "/1": device("/1", first, true),
      "/2": device("/2", second, secondConnected)
    };
  }

  function panel(): var {
    return PanelService.getPanel("networkPanel", output, false);
  }

  function visibleItems(item: var, matches: var): var {
    if (!item.visible)
      return [];
    let found = item.width > 0 && item.height > 0 && matches(item) ? [item] : [];
    for (const child of item.children)
      found = found.concat(visibleItems(child, matches));
    return found;
  }

  function content(): var {
    let item = panel().panelRegion;
    while (item.parent)
      item = item.parent;
    return item;
  }

  function texts(): var {
    return visibleItems(content(), item => typeof item.text === "string").map(item => item.text);
  }

  // Which of the known addresses can be read on screen now.
  function shown(): var {
    const all = first.concat(second);
    return texts().filter(text => all.includes(text));
  }

  function shows(expected: var): bool {
    return JSON.stringify(shown()) === JSON.stringify(expected);
  }

  function infoButtons(): var {
    return visibleItems(content(), item => item.tooltipText === I18n.tr("common.info"));
  }

  function clickAddress(text: string): void {
    const label = visibleItems(content(), item => item.text === text)[0];
    Array.from(label.children).find(child => child.cursorShape !== undefined).clicked(null);
  }

  function begin(): void {
    steps.start([
                  {
                    name: "the panel lists both interfaces, with no details open",
                    act: () => {
                      plug(true);
                      panel().open();
                    },
                    until: () => panel().isPanelVisible && panel().sizeAnimationComplete && infoButtons().length === 2 && shows([]),
                    detail: texts
                  },
                  {
                    name: "the second interface shows its own details",
                    act: () => infoButtons()[1].clicked(),
                    until: () => shows(second),
                    detail: shown
                  },
                  {
                    name: "its address is copied",
                    act: () => clickAddress(second[2]),
                    until: () => {
                      copied.reload();
                      return copied.text() !== "";
                    },
                    detail: () => copied.text()
                  },
                  {
                    name: "news from NetworkManager leaves it open",
                    act: () => plug(true),
                    settle: 4,
                    until: () => shows(second),
                    detail: shown
                  },
                  {
                    name: "without a connection it stays open and has no address",
                    act: () => plug(false),
                    settle: 4,
                    until: () => shows(secondOffline),
                    detail: shown
                  },
                  {
                    name: "the first interface replaces it",
                    act: () => infoButtons()[0].clicked(),
                    until: () => shows(first),
                    detail: shown
                  },
                  {
                    name: "a second click closes it",
                    act: () => infoButtons()[0].clicked(),
                    until: () => shows([]),
                    detail: shown
                  }
                ]);
  }
}
