#!/usr/bin/env python3
"""The bar toggles in Settings turn the bar of one output on or off, also the last one.
Settings stay reachable without any bar, also when panels need a bar on their output.

Run only inside an assigned Wayland test VM with two outputs:
  python3 -B Scripts/dev/bar-monitor-toggle-regression.py --workspace NEW_DISK_BACKED_DIR
Presses the real toggles in a private shell, then looks at the bar windows and the
panels that follow it.
"""
from full_shell_probe import probe_arguments, run_probe

MEMBERS = r'''
  readonly property string one: Quickshell.screens[0].name
  readonly property string two: Quickshell.screens[1].name

  FileView {
    id: barFile
    path: Settings.configDir + "settings/bar.json"
    blockLoading: true
    printErrors: false
  }

  function savedMonitors() {
    barFile.reload();
    try {
      return JSON.stringify(JSON.parse(barFile.text()).monitors);
    } catch (error) {
      return "";
    }
  }

  function find(item, test) {
    if (!item || test(item))
      return item ?? null;
    for (const child of item.children) {
      const found = find(child, test);
      if (found)
        return found;
    }
    return null;
  }

  function card(name) {
    const panel = PanelService.openedPanel;
    return panel ? find(panel, item => item.barEnabled !== undefined && item.screenName === name) : null;
  }

  function press(name) {
    find(card(name), item => item.toggled !== undefined && item.activate !== undefined).activate();
    return true;
  }

  function outputs(test) {
    return Quickshell.screens.map(screen => screen.name).filter(test);
  }

  // The outputs with a bar window, and those whose toggle is on.
  function seen() {
    return JSON.stringify([outputs(name => BarService.barTokenForScreen(name) !== 0), outputs(name => card(name)?.barEnabled)]);
  }

  // The list is right at once; the windows follow. A wrong list is not waited for.
  function bars(name, list, expected) {
    const stored = JSON.stringify(Settings.data.bar.monitors);
    const good = stored === JSON.stringify(list);
    if (good && seen() !== JSON.stringify([expected, expected]))
      return false;
    probeCheck(name, good, stored + " " + seen());
    return true;
  }

  function barsAre(expected) {
    return JSON.stringify(outputs(name => BarService.barTokenForScreen(name) !== 0)) === JSON.stringify(expected);
  }

  // Whether an output's panels exist
  function hosted(name) {
    return PanelService.hasPanel("settingsPanel-" + name);
  }

  // The outputs that may show panels, and those that have them.
  function panels(name, expected) {
    const actual = JSON.stringify([outputs(output => PanelService.canShowPanelsOnScreen({name: output})), outputs(hosted)]);
    probeCheck(name, actual === JSON.stringify([expected, expected]), actual);
    return true;
  }

  // The output the shell opened Settings on, and the other one
  property string here: ""
  readonly property string there: here === one ? two : one
  property var hostPanel: null
  property bool ipcDone: true

  Process {
    id: ipcCall
    onExited: shellRoot.ipcDone = true
  }

  function ipcSettings(...values) {
    ipcDone = false;
    ipcCall.command = ["qs", "-p", Quickshell.shellDir, "ipc", "call", "settings", ...values];
    ipcCall.running = true;
    return true;
  }

  function settingsOn() {
    return outputs(name => PanelService.getPanel("settingsPanel", {name}, false)?.isPanelOpen).join();
  }

  // The call ended, and Settings are open unless no output has panels at all.
  function ipcOpened() {
    return ipcDone && !IPCService.screenDetector.pendingRequest && (settingsOn() !== "" || outputs(hosted).length === 0);
  }
'''

STEPS = r'''
    () => {
      PanelService.openedPanel?.closeImmediately();
      Settings.data.ui.settingsPanelMode = "centered";
      Settings.data.bar.monitors = [];
      SettingsPanelService.openToTab(SettingsPanel.Tab.Bar, 3, Quickshell.screens[0]);
      return true;
    },
    () => card(one) !== null && card(two) !== null,
    () => bars("all-by-default", [], [one, two]),
    () => press(two),
    () => bars("one-of-all-off", [one], [one]),
    () => press(one),
    () => bars("last-one-off", ["<none>"], []),
    // Autosave may be first, so the file tells, not the receipt.
    () => {
      Settings.saveSelected([["bar"]], () => {});
      return true;
    },
    () => savedMonitors() === '["<none>"]',
    () => {
      probeCheck("choice-is-saved", true);
      return true;
    },
    () => press(two),
    () => bars("on-after-none", [two], [two]),
    () => press(one),
    () => bars("both-on", [two, one], [one, two]),
    () => {
      Settings.data.bar.monitors = ["GONE-1", one];
      return press(one);
    },
    () => bars("disconnected-output-stays", ["GONE-1"], []),
    () => press(two),
    () => bars("on-beside-a-disconnected-output", ["GONE-1", two], [two]),
    () => {
      Settings.data.bar.monitors = [];
      return true;
    },
    () => bars("empty-is-all-again", [], [one, two]),
    // Without the option to open panels anywhere, they follow the bar.
    () => {
      PanelService.openedPanel.closeImmediately();
      Settings.data.general.allowPanelsOnScreenWithoutBar = false;
      return true;
    },
    () => barsAre([one, two]) && panels("panels-on-every-output", [one, two]),
    () => {
      Settings.data.bar.monitors = [two];
      return true;
    },
    () => barsAre([two]) && panels("panels-beside-the-bar", [two]),
    () => {
      Settings.data.general.allowPanelsOnScreenWithoutBar = true;
      return true;
    },
    () => panels("panels-anywhere-when-allowed", [one, two]),
    () => {
      Settings.data.general.allowPanelsOnScreenWithoutBar = false;
      return true;
    },
    () => panels("panels-beside-the-bar-again", [two]),
'''

# Settings lose their last bar while they are open. START leaves the only bar beside them.
LAST_BAR = r'''
    () => {
      Settings.data.ui.settingsPanelMode = "attached";
      Settings.data.bar.monitors = [];
      return true;
    },
    () => barsAre([one, two]) && outputs(hosted).length === 2 && ipcSettings("openTab", "bar/3"),
    () => ipcOpened() && card(one) !== null && card(two) !== null,
    () => {
      here = settingsOn();
      START;
      return true;
    },
    () => barsAre([here]) && panels("LABEL: panels only beside the last bar", [here]),
    () => {
      hostPanel = PanelService.openedPanel;
      return press(here);
    },
    () => barsAre([]),
    () => panels("LABEL: panels on every output", [one, two]),
    () => {
      probeCheck("LABEL: Settings stay open", settingsOn() === here && PanelService.openedPanel === hostPanel, settingsOn());
      return ipcSettings("toggle");
    },
    () => ipcDone && !IPCService.screenDetector.pendingRequest && settingsOn() === "",
    () => ipcSettings("openTab", "bar/3"),
    () => ipcOpened(),
    () => {
      probeCheck("LABEL: Settings open again", settingsOn() === here, settingsOn());
      probeCheck("LABEL: the option is not changed", Settings.data.general.allowPanelsOnScreenWithoutBar === false);
      return true;
    }'''
LAST_BARS = {'all off': 'press(there)', 'only a disconnected one on': 'Settings.data.bar.monitors = ["GONE-1", here]'}
STEPS += ','.join(LAST_BAR.replace('LABEL', label).replace('START', start) for label, start in LAST_BARS.items())
STEPS += r''',
    // A bar on the other output takes the panels with it, once Settings are closed here.
    () => card(there) !== null && press(there),
    () => barsAre([there]),
    () => {
      const allowed = outputs(output => PanelService.canShowPanelsOnScreen({name: output}));
      probeCheck("Settings stay open when another bar comes", settingsOn() === here && allowed.join() === there, [settingsOn(), allowed]);
      return ipcSettings("open");
    },
    () => ipcDone && settingsOn() === there && !hosted(here),
    () => panels("panels follow the first bar", [there]),
    () => {
      probeCheck("Settings open beside the first bar", settingsOn() === there, settingsOn());
      return true;
    }
'''

EXPECTED = ['all-by-default', 'one-of-all-off', 'last-one-off', 'choice-is-saved', 'on-after-none', 'both-on',
            'disconnected-output-stays', 'on-beside-a-disconnected-output', 'empty-is-all-again', 'panels-on-every-output',
            'panels-beside-the-bar', 'panels-anywhere-when-allowed', 'panels-beside-the-bar-again',
            *(f'{label}: {case}' for label in LAST_BARS for case in (
                'panels only beside the last bar', 'panels on every output', 'Settings stay open',
                'Settings open again', 'the option is not changed')),
            'Settings stay open when another bar comes', 'panels follow the first bar', 'Settings open beside the first bar']

if __name__ == '__main__':
    raise SystemExit(run_probe(probe_arguments(__doc__), STEPS, EXPECTED, members=MEMBERS,
                               imports='import Quickshell.Io\nimport qs.Modules.Panels.Settings\nimport qs.Services.UI\n'))
