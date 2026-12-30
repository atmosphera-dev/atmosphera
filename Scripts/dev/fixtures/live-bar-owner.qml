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

  // A hidden dock stays loaded without a surface. On the screen are what reveals it and
  // its indicator.
  readonly property string hiddenDock: "strip, indicator, dock without a surface"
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

  // The bars on screen on the first two outputs, and the strips that reveal a hidden one
  function edges(): string {
    return Quickshell.screens.slice(0, 2).map(screen => BarService.barPlacementFor(screen.name).edge).join(",");
  }

  function revealStrips(): string {
    return shell.item.screens.instances.slice(0, 2).map(instance => openLoaders(instance).some(loader => "triggerSize" in loader.item)).join(",");
  }

  function commandStep(name: string, act: var, expected: string): var {
    return {
      name: name,
      act: act,
      settle: 10,
      until: () => edges() === expected,
      detail: () => [edges(), revealStrips()]
  };
  }

    // The first output auto-hides its bar, the second always shows it
    function mixedSteps(): var {
    const setMode = mode => Settings.setScreenOverride(Quickshell.screens[0].name, "displayMode", mode);
    return [commandStep("one bar auto-hides beside an always-visible one", () => {
    if (Quickshell.screens.length < 2)
    throw new Error("this case needs two outputs");
    setMode("auto_hide");
  }, "none,top"), commandStep("toggle hides the always-visible bar", () => BarService.toggleVisibility(), "none,none"),
    {
    name: "the auto-hiding bar can still be revealed on hover",
    until: () => revealStrips() === "true,false",
    detail: revealStrips
  },
    commandStep("a second toggle brings back only that bar", () => BarService.toggleVisibility(), "none,top"), commandStep("show shows both", () => BarService.show(), "top,top"), commandStep("hide hides both", () => BarService.hide(), "none,none"), commandStep("toggle shows both", () => BarService.toggleVisibility(), "top,top"), commandStep(
    "a second toggle hides both", () => BarService.toggleVisibility(), "none,none"), commandStep("always-visible bars are shown", () => {
    setMode("always_visible");
    BarService.show();
  }, "top,top"), commandStep("and hidden", () => BarService.hide(), "none,none"), commandStep("one that auto-hides from then on stays hidden", () => setMode("auto_hide"), "none,none"), commandStep("and toggle brings both back", () => BarService.toggleVisibility(), "top,top")];
  }

    function openLoaders(owner: var): var {
    const found = [];
    for (let i = 0; i < (owner?.data.length ?? 0); ++i)
    if (owner.data[i] instanceof Loader && owner.data[i].item)
    found.push(owner.data[i]);
    return found;
  }

    // The windows the first output's dock has loaded, whether they have a surface or not
    function dockWindows(): var {
    return openLoaders(shell.item.dock.item?.instances[0]).map(loader => loader.item);
  }

    // Each of them by its name, and whether it is on the screen
    function dockSurfaces(): string {
    return dockWindows().map(window => ("view" in window ? "dock" : "revealRect" in window ? "strip" : "indicator") + (window.backingWindowVisible ? "" : " without a surface")).join(", ");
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

    function recreationSteps(mode: string, surfaces: string): var {
    return [
    {
    name: mode + ": the dock is open beside a bar",
    act: () => Settings.data.dock.displayMode = mode,
    settle: 40,
    until: () => dockSurfaces() === surfaces && BarService.isBarReady(output),
    detail: dockSurfaces
  },
    {
    name: mode + ": a new bar window leaves the dock's windows alone",
    act: () => {
    keptWindows = dockWindows();
    keptToken = BarService.barTokenForScreen(output);
    recreateBarWindow();
  },
    settle: 10,
    until: () => BarService.isBarReady(output) && BarService.barTokenForScreen(output) !== keptToken && sameWindows() && dockSurfaces() === surfaces,
    detail: () => [dockSurfaces(), sameWindows(), keptToken, BarService.barTokenForScreen(output)]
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
    if (Quickshell.env("BAR_CASE") === "mixed") {
    steps.start(mixedSteps());
    return;
  }
    if (Quickshell.env("BAR_CASE") === "dock") {
    steps.start(recreationSteps("always_visible", "dock").concat(recreationSteps("auto_hide", hiddenDock), [
    {
    name: "a dock turned on after the bar is ready opens",
    act: () => {
    Settings.data.dock.enabled = false;
    if (dockWindows().length || !BarService.isBarReady(output))
    throw new Error("expected a ready bar and no dock");
    Settings.data.dock.enabled = true;
  },
    until: () => dockSurfaces() === hiddenDock,
    detail: dockSurfaces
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
    name: "a hide delay from before the bar was hidden and shown again is dropped",
    act: () => {
    BarService.peek();
    BarService.toggleVisibility();
    BarService.toggleVisibility();
  },
    settle: 25,
    until: () => edge() === "top",
    detail: edge
  },
    {
    name: "hide removes it and keeps hover reveal available",
    act: () => BarService.hide(),
    until: () => edge() === "none" && BarService.isBarAllowed(output),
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
    until: () => edge() === "none" && BarService.isBarAllowed(output),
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
