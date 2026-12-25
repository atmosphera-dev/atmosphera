import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.MainScreen
import qs.Scripts.dev.fixtures
import qs.Services.UI

// Presents bars and panels one state at a time. The runner compares the input
// region the compositor was given for the main surface in each state.
ShellRoot {
  id: root

  readonly property var output: Quickshell.screens[0] ?? null
  readonly property bool framed: Settings.data.bar.barType === "framed"
  property var barBackground: null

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

  function findBarBackground(object: var): var {
    if (!object)
      return null;
    if ("opacityFactor" in object && "holeWidth" in object)
      return object;
    const nested = [];
    for (const name of ["item", "contentItem"])
      if (name in object && object[name] && typeof object[name] === "object")
        nested.push(object[name]);
    if ("data" in object && object.data)
      for (let i = 0; i < object.data.length; ++i)
        nested.push(object.data[i]);
    for (const child of nested) {
      const found = findBarBackground(child);
      if (found)
        return found;
    }
    return null;
  }

  function painted(): real {
    barBackground = barBackground ?? findBarBackground(shell.item.instances[0]);
    if (!barBackground)
      throw new Error("bar background not found");
    return barBackground.fillColor.a;
  }

  function panel(name: string): var {
    return PanelService.getPanel(name, output, false);
  }

  function presented(name: string): bool {
    const target = panel(name);
    return target.isPanelOpen && target.isPanelVisible && target.sizeAnimationComplete && target.panelRegion.width > 0;
  }

  function rects(names: var): var {
    return {
      size: [output.width, output.height],
      panels: names.map(name => {
        const region = panel(name).panelRegion;
        return [region.x, region.y, region.width, region.height];
      })
    };
  }

  function begin(): void {
    console.log("OUTPUTS|" + Quickshell.screens.map(screen => screen.name).join(","));
    const barSteps = framed ? [
                                {
                                  name: "a hidden framed bar leaves its frame painted",
                                  act: () => {
                                    Settings.setScreenOverride(output.name, "position", "left");
                                    BarService.hide();
                                  },
                                  settle: 20,
                                  until: () => Settings.getBarPositionForScreen(output.name) === "left" && painted() === 1,
                                  detail: painted
                                }
                              ] : [
                                {
                                  name: "a hidden bar paints nothing",
                                  settle: 20,
                                  until: () => painted() === 0,
                                  detail: painted
                                },
                                {
                                  name: "a shown bar is painted",
                                  act: () => BarService.show(),
                                  settle: 10,
                                  until: () => painted() === 1,
                                  detail: painted
                                },
                                {
                                  name: "hiding it again leaves nothing painted",
                                  act: () => BarService.hide(),
                                  settle: 10,
                                  until: () => painted() === 0,
                                  detail: painted
                                }
                              ];
    steps.start(barSteps.concat([
                                  {
                                    name: "an overlay panel is open",
                                    act: () => {
                                      panel("clockPanel").closeOnClickOutside = false;
                                      panel("clockPanel").open();
                                    },
                                    settle: 20,
                                    until: () => presented("clockPanel"),
                                    detail: () => rects(["clockPanel"])
                                  },
                                  {
                                    name: "a second panel coexists with it",
                                    act: () => {
                                      panel("audioPanel").exclusiveOpen = false;
                                      panel("audioPanel").open();
                                    },
                                    settle: 20,
                                    until: () => presented("clockPanel") && presented("audioPanel"),
                                    detail: () => rects(["clockPanel", "audioPanel"])
                                  },
                                  {
                                    name: "a dismissible panel is open",
                                    act: () => {
                                      panel("audioPanel").closeImmediately();
                                      panel("clockPanel").closeImmediately();
                                      panel("clockPanel").closeOnClickOutside = true;
                                      panel("clockPanel").open();
                                    },
                                    settle: 20,
                                    until: () => presented("clockPanel"),
                                    detail: () => rects(["clockPanel"])
                                  },
                                  {
                                    name: "every panel is closed",
                                    act: () => panel("clockPanel").closeImmediately(),
                                    settle: 20,
                                    until: () => PanelService.openedPanel === null && PanelService.coexistingPanel === null,
                                    detail: () => rects([])
                                  }
                                ]));
  }
}
