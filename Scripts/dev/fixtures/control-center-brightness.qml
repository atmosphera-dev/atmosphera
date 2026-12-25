import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.MainScreen
import qs.Scripts.dev.fixtures
import qs.Services.Hardware
import qs.Services.UI

// The brightness card in the real Control Center, opened on each of two outputs
// with a backlight of its own.
ShellRoot {
  id: root

  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    sourceComponent: AllScreens {}
    onLoaded: root.begin()
  }

  FixtureSteps {
    id: steps
  }

  function panel(output: int): var {
    return PanelService.getPanel("controlCenterPanel", Quickshell.screens[output], false);
  }

  function find(item: var, matches: var): var {
    if (matches(item))
      return item;
    for (const child of Array.from(item.children)) {
      const found = find(child, matches);
      if (found)
        return found;
    }
    return null;
  }

  function slider(output: int): var {
    const card = find(panel(output), item => "brightnessMonitor" in item);
    return card ? find(card, item => "heightRatio" in item) : null;
  }

  function levels(): var {
    return Quickshell.screens.slice(0, 2).map(screen => Math.round(100 * (BrightnessService.getMonitorForScreen(screen)?.brightness ?? -1)));
  }

  function shown(output: int): int {
    return Math.round(100 * (slider(output)?.value ?? -1));
  }

  function detail(): var {
    return [levels(), shown(0), shown(1)];
  }

  function begin(): void {
    steps.start([
                  {
                    name: "each output has its own brightness",
                    act: () => {
                      if (Quickshell.screens.length < 2)
                        throw new Error("this case needs two outputs");
                      Settings.data.brightness.backlightDeviceMappings = ["first", "second"].map((device, output) => ({
                        output: Quickshell.screens[output].name,
                        device: Quickshell.env("BACKLIGHT") + "/" + device
                      }));
                    },
                    until: () => panel(0) && panel(1) && levels().join() === "80,30",
                    detail: levels
                  },
                  {
                    name: "the card on the second output shows that output",
                    act: () => panel(1).open(),
                    until: () => panel(1).isPanelVisible && shown(1) === 30,
                    detail: detail
                  },
                  {
                    name: "moving it changes that output only",
                    act: () => {
                      slider(1).increase();
                      slider(1).moved();
                    },
                    until: () => levels().join() === "80,31" && shown(1) === 31,
                    detail: detail
                  },
                  {
                    name: "the card on the first output shows the first",
                    act: () => {
                      panel(1).closeImmediately();
                      panel(0).open();
                    },
                    until: () => panel(0).isPanelVisible && shown(0) === 80,
                    detail: detail
                  }
                ]);
  }
}
