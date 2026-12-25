import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.MainScreen
import qs.Scripts.dev.fixtures
import qs.Services.UI

// One custom button on the real bars of two outputs, reached through real IPC.
ShellRoot {
  id: root

  property var texts: []
  property var kept: []

  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    sourceComponent: AllScreens {}
    onLoaded: root.begin()
  }

  FixtureSteps {
    id: steps
  }

  function buttons(): var {
    return Quickshell.screens.slice(0, 2).map(screen => BarService.lookupWidget("CustomButton", screen.name) ?? null);
  }

  function readTexts(): var {
    return buttons().map(button => button?._dynamicText ?? "");
  }

  function names(): var {
    return buttons().map(button => button?.ipcIdentifier ?? null);
  }

  function refreshStep(name: string, identifier: string): var {
    return {
      name: name,
      act: () => {
        texts = readTexts();
        Quickshell.execDetached(["qs", "-p", Quickshell.shellDir + "/steps-probe.qml", "ipc", "call", "cb", "refresh", identifier]);
      },
      // The command prints something else every time. The settling shows that only one ran.
      settle: 10,
      until: () => readTexts().filter((text, output) => text !== texts[output]).length === 1,
      detail: () => [texts, readTexts(), names()]
  };
  }

    function renameStep(name: string, identifier: string): var {
    return {
    name: name,
    act: () => {
    kept = buttons();
    const button = JSON.parse(Quickshell.env("CUSTOM_BUTTON"));
    button.ipcIdentifier = identifier;
    Settings.data.bar.widgets.left = [button];
  },
    until: () => names().every(current => current === identifier) && readTexts().every(text => text !== ""),
    detail: () => [names(), "same widgets: " + buttons().every((button, output) => button === kept[output])]
  };
  }

    function begin(): void {
    steps.start([
    {
    name: "both bars show the button",
    act: () => {
    if (Quickshell.screens.length < 2)
    throw new Error("this case needs two outputs");
  },
    until: () => readTexts().every(text => text !== ""),
    detail: readTexts
  },
    refreshStep("one of them answers a refresh", "alpha"), renameStep("it is renamed in the settings", "beta"), refreshStep("one answers to the new name", "beta"), renameStep("its name is removed", ""), renameStep("it is named again", "gamma"), refreshStep("one answers to that name", "gamma")]);
  }
  }
