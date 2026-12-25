import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.MainScreen
import qs.Scripts.dev.fixtures
import qs.Services.UI

// Two real popup hosts on one output beside a real auto-hide bar. Keep the
// pointer away from the bar while it runs.
ShellRoot {
  id: root

  readonly property var output: Quickshell.screens[0] ?? null
  readonly property PopupMenuWindow first: firstLoader.item as PopupMenuWindow
  readonly property PopupMenuWindow second: secondLoader.item as PopupMenuWindow

  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    sourceComponent: AllScreens {}
    onLoaded: {
      firstLoader.active = true;
      secondLoader.active = true;
      root.begin();
    }
  }

  component Host: PopupMenuWindow {
    shellScreen: root.output
    legacyAvailable: false
  }
  Loader {
    id: firstLoader
    active: false
    sourceComponent: Host {}
  }
  Loader {
    id: secondLoader
    active: false
    sourceComponent: Host {}
  }

  // A menu that may refuse to close, like an editor with unsaved changes
  component GuardedMenu: QtObject {
    property bool accepts: true
    function requestClose(): bool {
      return accepts;
    }
  }
  component ChainedMenu: QtObject {
    function hideMenu(): void {
      root.first.showContextMenu(firstMenu);
    }
  }
  GuardedMenu {
    id: firstMenu
  }
  GuardedMenu {
    id: secondMenu
  }
  ChainedMenu {
    id: chainedMenu
  }

  FixtureSteps {
    id: steps
  }

  function barShown(): bool {
    return BarService.barPlacementFor(output.name).edge === "top";
  }

  function state(): var {
    return {
      popupOpen: BarService.popupOpen,
      barShown: barShown(),
      first: first?.visible ?? null,
      second: second?.visible ?? null
    };
  }

  function begin(): void {
    steps.start([
                  {
                    name: "closing an empty host keeps the bar for another host's menu",
                    act: () => {
                      first.showContextMenu(firstMenu);
                      second.close();
                      BarService.peek();
                    },
                    settle: 40,
                    until: () => BarService.popupOpen && barShown() && first.popupContentItem === firstMenu,
                    detail: state
                  },
                  {
                    name: "closing one of two menus keeps the bar for the other",
                    act: () => {
                      second.showContextMenu(secondMenu);
                      first.close();
                    },
                    settle: 40,
                    until: () => BarService.popupOpen && barShown() && second.visible && !first.visible,
                    detail: state
                  },
                  {
                    name: "closing the last menu, twice, lets the bar hide",
                    act: () => {
                      second.close();
                      second.close();
                    },
                    until: () => !BarService.popupOpen && !barShown(),
                    detail: state
                  },
                  {
                    name: "a refused close keeps the bar",
                    act: () => {
                      firstMenu.accepts = false;
                      first.showContextMenu(firstMenu);
                      BarService.peek();
                      if (first.close())
                        throw new Error("the guarded menu was closed");
                    },
                    settle: 40,
                    until: () => BarService.popupOpen && barShown() && first.visible,
                    detail: state
                  },
                  {
                    name: "so does hiding the refusing host from outside",
                    act: () => first.visible = false,
                    settle: 40,
                    until: () => BarService.popupOpen && barShown() && first.visible,
                    detail: state
                  },
                  {
                    name: "an accepted close releases it",
                    act: () => {
                      firstMenu.accepts = true;
                      first.close();
                    },
                    until: () => !BarService.popupOpen && !barShown() && !first.visible,
                    detail: state
                  },
                  {
                    name: "a menu opened while another closes holds its own demand",
                    act: () => {
                      first.showContextMenu(chainedMenu);
                      first.close();
                    },
                    settle: 5,
                    until: () => BarService.popupOpen && first.popupContentItem === firstMenu,
                    detail: state
                  },
                  {
                    name: "destroying a replaced host releases only what it held",
                    act: () => {
                      second.showContextMenu(secondMenu);
                      firstLoader.active = false;
                    },
                    settle: 5,
                    until: () => first === null && BarService.popupOpen && PanelService.getPluginPopupMenuWindow(output) === second,
                    detail: state
                  },
                  {
                    name: "destroying the last host releases the bar and its lookup",
                    act: () => secondLoader.active = false,
                    settle: 5,
                    until: () => second === null && !BarService.popupOpen && PanelService.getPluginPopupMenuWindow(output) === null,
                    detail: state
                  },
                  {
                    name: "an output name never finds an inherited object",
                    until: () => PanelService.getPluginPopupMenuWindow({
                                                                         name: "toString"
                                                                       }) === null
                  }
                ]);
  }
}
