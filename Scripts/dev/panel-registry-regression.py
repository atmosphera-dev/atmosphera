#!/usr/bin/env python3
"""A panel is forgotten when it is torn down, so requests reach a panel that exists.

Run only inside an assigned Wayland test VM with two outputs:
  python3 -B Scripts/dev/panel-registry-regression.py --workspace NEW_DISK_BACKED_DIR
Panels are kept to outputs with a bar, and the bar of the first output goes away
and comes back. Dialogs are asked for over `qs ipc`; they belong on that output.
"""
from full_shell_probe import probe_arguments, run_probe

MEMBERS = r'''
  readonly property var first: Quickshell.screens[0]
  readonly property var second: Quickshell.screens[1]
  property bool ipcDone: true
  property int closes: 0
  property var twins: []
  property var loaded: []
  property int others: 0

  Component {
    id: loadedPanel
    Loader {
      id: loader
      required property string name
      anchors.fill: parent
      sourceComponent: ClockPanel {
        objectName: "loaded-" + loader.name
        screen: shellRoot.first
      }
    }
  }

  Process {
    id: ipcCall
    onExited: shellRoot.ipcDone = true
  }

  Connections {
    target: PanelService
    function onDidClose() { shellRoot.closes++; }
  }

  Component {
    id: twin
    QtObject { objectName: "twinPanel-test" }
  }

  function dialog(...values) {
    ipcDone = false;
    ipcCall.command = ["qs", "-p", Quickshell.shellDir, "ipc", "call", "dialog", ...values];
    ipcCall.running = true;
    return true;
  }

  function panel(name, screen) {
    return PanelService.getPanel(name, screen, false);
  }

  function namesOn(screen) {
    return Object.keys(PanelService.registeredPanels).filter(name => name.endsWith("-" + screen.name));
  }

  // The outputs with a dialog on them. A removed panel can throw.
  function dialogs() {
    return Quickshell.screens.map(screen => screen.name).filter(name => {
      try {
        return PanelService.registeredPanels["dialogPanel-" + name]?.visible === true;
      } catch (error) {
        return false;
      }
    }).join();
  }
'''

STEPS = r'''
    () => {
      PanelService.openedPanel?.closeImmediately();
      Settings.data.general.allowPanelsOnScreenWithoutBar = false;
      Settings.data.ui.settingsPanelMode = "attached";
      return PanelService.openedPanel === null && panel("settingsPanel", first) !== null && panel("settingsPanel", second) !== null;
    },
    () => {
      loaded = ["one", "two"].map(name => loadedPanel.createObject(panel("clockPanel", first).parent, {name}));
      loaded[0].item.open();
      return true;
    },
    () => PanelService.openedPanel?.isPanelVisible === true,
    () => {
      // One panel closes while the other opens, so both slots are taken.
      loaded[1].item.open();
      const taken = PanelService.openedPanel === loaded[1].item && PanelService.closingPanel === loaded[0].item;
      closes = 0;
      loaded.forEach(loader => loader.active = false);
      const slots = [PanelService.openedPanel, PanelService.closingPanel, ...PanelService.backgroundSlotAssignments];
      probeCheck("removed-panels-leave-their-slots", taken && slots.every(slot => slot === null) && closes > 0, [taken, slots.map(String), closes]);
      loaded.forEach(loader => loader.destroy());
      others = namesOn(second).length;
      Settings.data.bar.monitors = [second.name];
      return true;
    },
    // Its screen was kept for the panels that were open until now.
    () => namesOn(first).length === 0,
    () => {
      const names = Object.keys(PanelService.registeredPanels).filter(name => name.startsWith("loaded"));
      probeCheck("removed-panels-are-forgotten", names.length === 0 && others > 0 && namesOn(second).length === others, [names, others, namesOn(second).length]);
      return true;
    },
    () => BarService.barTokenForScreen(first.name) === 0,
    () => dialog("alert", "without a bar", Quickshell.shellDir + "/reply-1"),
    () => ipcDone,
    () => {
      probeCheck("request-reaches-the-other-output", dialogs() === second.name, dialogs());
      return dialog("cancel", Quickshell.shellDir + "/reply-1");
    },
    () => ipcDone && dialogs() === "",
    () => {
      Settings.data.bar.monitors = [];
      return true;
    },
    () => BarService.barTokenForScreen(first.name) !== 0,
    () => dialog("alert", "with a bar", Quickshell.shellDir + "/reply-2"),
    () => ipcDone,
    () => {
      probeCheck("request-is-back-with-the-bar", dialogs() === first.name, dialogs());
      return dialog("cancel", Quickshell.shellDir + "/reply-2");
    },
    () => ipcDone && dialogs() === "",
    // A replacement that is there first is not forgotten with the old one.
    () => {
      twins = [twin.createObject(shellRoot), twin.createObject(shellRoot)];
      twins.forEach(PanelService.registerPanel);
      twins[0].Component.destruction.connect(() => closes = -1);
      twins[0].destroy();
      return true;
    },
    () => closes === -1,
    () => {
      probeCheck("replacement-stays", PanelService.registeredPanels["twinPanel-test"] === twins[1]);
      twins[1].Component.destruction.connect(() => closes = -2);
      twins[1].destroy();
      return true;
    },
    () => closes === -2,
    () => {
      probeCheck("and-goes-with-itself", !PanelService.hasPanel("twinPanel-test"));
      return true;
    }
'''

EXPECTED = ['removed-panels-leave-their-slots', 'removed-panels-are-forgotten', 'request-reaches-the-other-output',
            'request-is-back-with-the-bar', 'replacement-stays', 'and-goes-with-itself']

if __name__ == '__main__':
    raise SystemExit(run_probe(probe_arguments(__doc__), STEPS, EXPECTED, members=MEMBERS,
                               imports='import Quickshell.Io\nimport qs.Modules.Panels.Clock\nimport qs.Services.UI\n'))
