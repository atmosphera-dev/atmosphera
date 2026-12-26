#!/usr/bin/env python3
"""An open panel stays when its screen may no longer show panels, and new ones open elsewhere.

Run only inside an assigned Wayland test VM with two outputs:
  python3 -B Scripts/dev/panel-kept-regression.py --workspace NEW_DISK_BACKED_DIR
Panels are kept to outputs with a bar, and at first none has one, so Settings open on
the first output. A bar comes to the second one while a hook edit is not saved.
"""
from full_shell_probe import probe_arguments, run_probe

MEMBERS = r'''
  readonly property var first: Quickshell.screens[0]
  readonly property var second: Quickshell.screens[1]
  property var settings: null
  property var popup: null
  property var ends: []
  property int asked: 0

  // Stands for an editor of a desktop widget: its popup closes only when it agrees.
  QtObject {
    id: guarded
    property bool visible: true
    property bool agrees: false
    function requestClose() {
      shellRoot.asked++;
      return agrees;
    }
  }

  function popupOn(screen) {
    return PanelService.getPluginPopupMenuWindow(screen);
  }

  function find(item, test) {
    if (!item || test(item))
      return item ?? null;
    for (const child of item.children ?? []) {
      const found = find(child, test);
      if (found)
        return found;
    }
    return null;
  }

  function hookPage() {
    return find(PanelService.openedPanel, item => item.renderHandlerRow !== undefined);
  }

  function typed() {
    return find(popup.contentItem, item => item.text === "echo unsaved") !== null;
  }

  function hosted(screen) {
    return PanelService.hasPanel("settingsPanel-" + screen.name);
  }

  function bar(screen) {
    return BarService.barTokenForScreen(screen.name) !== 0;
  }

  // Where a panel opens that is asked for on the first output
  function opensOn(name) {
    return PanelService.getPanel(name, first)?.screen.name ?? "";
  }

  function kept() {
    return !!settings?.isPanelOpen && !settings.isClosing && !!popup?.visible && typed() && hosted(first);
  }
'''

STEPS = r'''
    () => {
      PanelService.openedPanel?.closeImmediately();
      Settings.data.general.allowPanelsOnScreenWithoutBar = false;
      Settings.data.general.animationDisabled = false;
      Settings.data.ui.settingsPanelMode = "attached";
      Settings.data.hooks.enabled = true;
      Settings.data.bar.monitors = ["GONE-1"];
      return true;
    },
    () => !bar(first) && !bar(second) && hosted(first) && hosted(second),
    () => popupOn(first)?.showDialog(guarded),
    () => {
      const legacy = PanelService.getPopupMenuWindow(first);
      const clock = PanelService.getPanel("clockPanel", first);
      clock.open();
      probeCheck("a-guarded-popup-is-asked", asked === 1 && !clock.isPanelOpen && PanelService.openedPanel === null && popupOn(first).popupContentItem === guarded, [asked, clock.isPanelOpen]);
      guarded.agrees = true;
      clock.open();
      probeCheck("and-lets-the-panel-open", asked === 2 && clock.isPanelOpen && popupOn(first).popupContentItem === null, [asked, clock.isPanelOpen]);
      probeCheck("bar-menus-stay-unavailable", legacy === null && PanelService.getPopupMenuWindow(first) === null);
      clock.closeImmediately();
      return true;
    },
    () => {
      SettingsPanelService.openToTab(SettingsPanel.Tab.Hooks, 1, first);
      return true;
    },
    () => PanelService.openedPanel?.isPanelVisible && hookPage() !== null,
    () => {
      settings = PanelService.openedPanel;
      settings.closed.connect(() => ends.push("closed"));
      settings.Component.destruction.connect(() => ends.push("gone"));
      const page = hookPage();
      page.openEdit("Lock", "", "", "lockAction", () => {});
      popup = Array.from(page.resources).find(item => item.openEditor !== undefined);
      popup.setValue("echo unsaved");
      return true;
    },
    () => popup.visible && typed(),
    () => {
      Settings.data.bar.monitors = ["GONE-1", second.name];
      return true;
    },
    () => bar(second),
    () => {
      probeCheck("unsaved-edit-stays", kept() && ends.length === 0, [settings?.isPanelOpen, popup?.visible, hosted(first), ends]);
      const others = ["clockPanel", "controlCenterPanel", "launcherPanel", "dialogPanel"].map(opensOn);
      probeCheck("new-panels-open-beside-the-bar", others.every(name => name === second.name), others);
      probeCheck("the-open-panel-is-still-found", opensOn("settingsPanel") === first.name, opensOn("settingsPanel"));
      // Another panel would cover the edit, so it asks first.
      PanelService.getPanel("clockPanel", first).open();
      probeCheck("another-panel-waits-for-the-edit", kept() && popup.discardPending && PanelService.openedPanel === settings, String(PanelService.openedPanel));
      popup.keepEditing();
      probeCheck("closing-waits-for-the-edit", settings.close() === false && kept() && popup.discardPending);
      popup.confirmDiscard();
      settings.close();
      probeCheck("the-screen-is-kept-while-closing", settings.isClosing && hosted(first) && ends.length === 0, [settings.isClosing, ends]);
      return true;
    },
    () => !hosted(first),
    () => {
      probeCheck("the-panel-closes-before-its-screen-goes", ends.join() === "closed,gone", ends);
      probeCheck("the-other-screen-stays", hosted(second) && opensOn("settingsPanel") === second.name && PanelService.openedPanel === null, opensOn("settingsPanel"));
      PanelService.getPanel("settingsPanel", first).open();
      return true;
    },
    () => PanelService.openedPanel?.isPanelVisible === true,
    () => {
      probeCheck("settings-open-beside-the-bar", PanelService.openedPanel.screen === second, String(PanelService.openedPanel));
      PanelService.openedPanel.closeImmediately();
      Settings.data.bar.monitors = ["GONE-1"];
      return true;
    },
    // Two more panels open while one still closes, so it loses its slot.
    () => hosted(first) && !bar(second),
    () => {
      ends = [];
      const center = PanelService.getPanel("controlCenterPanel", first);
      center.closed.connect(() => ends.push("closed"));
      center.Component.destruction.connect(() => ends.push("gone"));
      center.open();
      return true;
    },
    () => PanelService.openedPanel?.isPanelVisible === true,
    () => {
      Settings.data.bar.monitors = ["GONE-1", second.name];
      const center = PanelService.openedPanel;
      PanelService.getPanel("clockPanel", second).open();
      PanelService.getPanel("settingsPanel", second).open();
      probeCheck("a-closing-panel-loses-its-slot", center.isClosing && ![PanelService.openedPanel, PanelService.closingPanel].includes(center), String(PanelService.closingPanel));
      return true;
    },
    () => !hosted(first),
    () => {
      probeCheck("and-still-closes-before-its-screen-goes", ends.join() === "closed,gone", ends);
      return true;
    }
'''

EXPECTED = ['a-guarded-popup-is-asked', 'and-lets-the-panel-open', 'bar-menus-stay-unavailable',
            'unsaved-edit-stays', 'new-panels-open-beside-the-bar', 'the-open-panel-is-still-found',
            'another-panel-waits-for-the-edit', 'closing-waits-for-the-edit', 'the-screen-is-kept-while-closing',
            'the-panel-closes-before-its-screen-goes', 'the-other-screen-stays', 'settings-open-beside-the-bar',
            'a-closing-panel-loses-its-slot', 'and-still-closes-before-its-screen-goes']


def main():
    args = probe_arguments(__doc__)
    status = run_probe(args, STEPS, EXPECTED, members=MEMBERS,
                       imports='import qs.Modules.Panels.Settings\nimport qs.Services.UI\n')
    loops = [line for line in (args.workspace / 'shell.log').read_text(errors='replace').splitlines() if 'Binding loop' in line]
    print(f"{'FAIL' if loops else 'PASS'} no-binding-loop {loops or ''}")
    return 1 if loops else status


if __name__ == '__main__':
    raise SystemExit(main())
