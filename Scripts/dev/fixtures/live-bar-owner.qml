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

  Loader {
    active: Settings.isLoaded
    sourceComponent: Item {
      AllScreens {}
      Dock {}
      Component.onCompleted: root.begin()
    }
  }

  FixtureSteps {
    id: steps
  }

  function edge(): string {
    return BarService.barPlacementFor(output).edge;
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
