import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Dock
import qs.Modules.MainScreen
import qs.Scripts.dev.fixtures
import qs.Services.UI

// The real bar surface, driven only by the commands IPC uses. Keep the pointer
// away from the bar while it runs.
ShellRoot {
  id: root

  readonly property string output: Quickshell.screens[0]?.name ?? ""

  SettingsBootstrap {}

  property var keptWindows: []
  property int keptToken: 0

  Loader {
    id: shell
    active: Settings.isLoaded
    sourceComponent: Item {
      property alias dock: dockLoader
      property alias screens: allScreens
      AllScreens {
        id: allScreens
      }
      Dock {
        id: dockLoader
      }
      Component.onCompleted: root.begin()
    }
  }

  FixtureSteps {
    id: steps
  }

  function edge(): string {
    return BarService.barPlacementFor(output).edge;
  }

  function openLoaders(owner: var): var {
    const found = [];
    for (let i = 0; i < (owner?.data.length ?? 0); ++i)
      if (owner.data[i] instanceof Loader && owner.data[i].item)
        found.push(owner.data[i]);
    return found;
  }

  // The windows the first output's dock has open
  function dockWindows(): var {
    return openLoaders(shell.item.dock.item?.instances[0]).map(loader => loader.item);
  }

  function recreateBarWindow(): void {
    const loader = openLoaders(shell.item.screens.instances[0]).find(candidate => "barState" in candidate.item);
    loader.active = false;
    if (BarService.isBarReady(output))
      throw new Error("the bar window was not taken away");
    loader.active = true;
  }

  function sameWindows(): bool {
    const now = dockWindows();
    return now.length === keptWindows.length && now.every((window, index) => window === keptWindows[index]);
  }

  // An always visible dock has its own window open, a hidden one its reveal strip and indicator
  function recreationSteps(mode: string, count: int): var {
    return [
          {
            name: mode + ": the dock is open beside a bar",
            act: () => Settings.data.dock.displayMode = mode,
            settle: 40,
            until: () => dockWindows().length === count && BarService.isBarReady(output),
            detail: () => dockWindows().length
          },
          {
            name: mode + ": a new bar window leaves the dock's windows alone",
            act: () => {
              keptWindows = dockWindows();
              keptToken = BarService.barTokenForScreen(output);
              recreateBarWindow();
            },
            settle: 10,
            until: () => BarService.isBarReady(output) && BarService.barTokenForScreen(output) !== keptToken && sameWindows(),
            detail: () => [dockWindows().length, sameWindows(), keptToken, BarService.barTokenForScreen(output)]
  }
  ];
}

function begin(): void {
  // The runner reads the surfaces that the dock and bar created.
  if (Quickshell.env("BAR_CASE") === "surfaces") {
    steps.start([
                  {
                    name: "startup settled",
                    settle: 30,
                    until: () => output !== "",
                    detail: edge
                  }
                ]);
    return;
  }
  if (Quickshell.env("BAR_CASE") === "dock") {
    steps.start(recreationSteps("always_visible", 1).concat(recreationSteps("auto_hide", 2), [
                                                              {
                                                                name: "a dock turned on after the bar is ready opens",
                                                                act: () => {
                                                                  Settings.data.dock.enabled = false;
                                                                  if (dockWindows().length || !BarService.isBarReady(output))
                                                                    throw new Error("expected a ready bar and no dock");
                                                                  Settings.data.dock.enabled = true;
                                                                },
                                                                until: () => dockWindows().length === 2,
                                                                detail: () => dockWindows().length
                                                              }
                                                            ]));
    return;
  }
  steps.start([
                {
                  name: "an auto-hide bar starts hidden",
                  settle: 20,
                  until: () => output !== "" && edge() === "none",
                  detail: edge
                },
                {
                  name: "show presents a bar the pointer never reached",
                  act: () => BarService.show(),
                  until: () => edge() === "top",
                  detail: edge
                },
                {
                  name: "an unrelated override leaves it shown",
                  act: () => Settings.setScreenOverride(output, "density", "compact"),
                  settle: 20,
                  until: () => Settings.getBarDensityForScreen(output) === "compact" && edge() === "top",
                  detail: edge
                },
                {
                  name: "hide removes it and keeps hover reveal available",
                  act: () => BarService.hide(),
                  until: () => edge() === "none" && BarService.effectivelyVisible,
                  detail: () => [edge(), BarService.isVisible]
},
              {
                name: "toggle presents it again",
                act: () => BarService.toggleVisibility(),
                until: () => edge() === "top",
                detail: edge
              },
              {
                name: "toggle removes it",
                act: () => BarService.toggleVisibility(),
                until: () => edge() === "none" && BarService.effectivelyVisible,
                detail: edge
              },
              {
                name: "peek presents it",
                act: () => BarService.peek(),
                until: () => edge() === "top",
                detail: edge
              },
              {
                name: "and then hides it without any pointer",
                until: () => edge() === "none",
                detail: edge
              },
              {
                name: "leaving auto-hide presents the bar",
                act: () => Settings.setScreenOverride(output, "displayMode", "always_visible"),
                until: () => edge() === "top",
                detail: edge
              },
              {
                name: "position none retires the bar",
                act: () => Settings.setScreenOverride(output, "position", "none"),
                until: () => edge() === "none",
                detail: edge
              },
              {
                name: "returning to an edge presents a new bar",
                act: () => Settings.setScreenOverride(output, "position", "bottom"),
                until: () => edge() === "bottom",
                detail: edge
              }
              ]);
}
}
