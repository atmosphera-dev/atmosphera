#!/usr/bin/env python3
"""The bar toggles in Settings turn the bar of one output on or off, also the last one.

Run only inside an assigned Wayland test VM with two outputs:
  python3 -B Scripts/dev/bar-monitor-toggle-regression.py --workspace NEW_DISK_BACKED_DIR
Presses the real toggles in a private shell, then looks at the bar windows and the
panels that follow it.
"""
from full_shell_probe import probe_arguments, run_probe

MEMBERS = r'''
  readonly property string one: Quickshell.screens[0].name
  readonly property string two: Quickshell.screens[1].name
  property var savedBar: null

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

  // Which outputs may show panels, once the bar windows are the expected ones.
  function panels(name, expected) {
    if (JSON.stringify(outputs(output => BarService.barTokenForScreen(output) !== 0)) !== JSON.stringify(expected))
      return false;
    const actual = JSON.stringify(outputs(output => PanelService.canShowPanelsOnScreen({name: output})));
    probeCheck(name, actual === JSON.stringify(expected), actual);
    return true;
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
    () => {
      Settings.saveSelected([["bar"]], receipt => savedBar = receipt);
      return true;
    },
    () => savedBar !== null,
    () => {
      probeCheck("choice-is-saved", savedBar.status === "saved", savedBar.status);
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
    () => panels("panels-on-every-output", [one, two]),
    () => {
      Settings.data.bar.monitors = [two];
      return true;
    },
    () => panels("panels-beside-the-bar", [two]),
    () => {
      Settings.data.bar.monitors = ["<none>"];
      return true;
    },
    () => panels("no-panels-without-a-bar", [])
'''

EXPECTED = ['all-by-default', 'one-of-all-off', 'last-one-off', 'choice-is-saved', 'on-after-none', 'both-on',
            'disconnected-output-stays', 'on-beside-a-disconnected-output', 'empty-is-all-again', 'panels-on-every-output',
            'panels-beside-the-bar', 'no-panels-without-a-bar']

if __name__ == '__main__':
    raise SystemExit(run_probe(probe_arguments(__doc__), STEPS, EXPECTED, members=MEMBERS,
                               imports='import qs.Modules.Panels.Settings\nimport qs.Services.UI\n'))
