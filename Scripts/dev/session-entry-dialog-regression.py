#!/usr/bin/env python3
"""Opening a session entry's settings is not an edit; each edit saves one field.

Run only inside an assigned Wayland test VM:
  python3 -B Scripts/dev/session-entry-dialog-regression.py --workspace NEW_DISK_BACKED_DIR
Uses the real Session Menu settings tab and dialog with a private profile.
"""
from full_shell_probe import probe_arguments, run_probe

MEMBERS = r'''
  property var entryDialog: null
  property var entryEdits: []
  property string entryBaseline: ""

  FloatingWindow {
    id: entryWindow
    visible: false
    implicitWidth: 900
    implicitHeight: 900
    Loader {
      id: entryTab
      anchors.fill: parent
      active: false
      sourceComponent: SessionMenuTab {}
    }
  }

  function entrySaved(field) {
    return Settings.data.sessionMenu.powerOptions.find(option => option.action === "lock")[field];
  }

  function entrySnapshot() {
    return JSON.stringify(Settings.data.sessionMenu.powerOptions);
  }

  function entryFind(item, matches) {
    if (matches(item))
      return item;
    for (const child of item.children ?? []) {
      const found = entryFind(child, matches);
      if (found)
        return found;
    }
    return null;
  }

  function entryCommandInput() {
    return entryFind(entryDialog.contentItem, item => item.inputItem !== undefined && item.editCommitted !== undefined);
  }

  function entryRecorder() {
    return entryFind(entryDialog.contentItem, item => item.maxKeybinds !== undefined);
  }

  function entryButton(owner) {
    return entryFind(owner, item => item.icon === Icon.close && item.clicked !== undefined && item.visible);
  }

  function entryOpen() {
    entryEdits = [];
    entryTab.item.openEntrySettingsDialog(entryTab.item.entriesModel.findIndex(entry => entry.id === "lock"));
    entryDialog = entryTab.item._activeDialog;
    entryDialog.updateEntryProperties.connect((index, properties) => entryEdits.push(JSON.stringify(properties)));
    return true;
  }

  function entryCheck(name, edits, command, keybind) {
    probeCheck(name, entryEdits.join(";") === edits && entrySaved("command") === command && entrySaved("keybind") === keybind,
               {edits: entryEdits, command: entrySaved("command"), keybind: entrySaved("keybind")});
    entryEdits = [];
  }
'''

STEPS = r'''
    // Buttons are found by icon, so the icons must be loaded.
    () => Icon.close !== undefined,
    () => {
      if (PanelService.openedPanel)
        PanelService.openedPanel.closeImmediately();
      Settings.data.sessionMenu.powerOptions = [
        {action: "lock", enabled: true, countdownEnabled: true, command: "my-locker --now", keybind: "Ctrl+Alt+L"},
        {action: "logout", enabled: true, countdownEnabled: false, command: "", keybind: "2"}
      ];
      entryWindow.visible = true;
      entryTab.active = true;
      return true;
    },
    () => entryTab.item !== null && entryTab.item.entriesModel.length > 0,
    () => {
      entryBaseline = entrySnapshot();
      return entryOpen();
    },
    () => entryDialog.opened,
    () => {
      probeCheck("dialog-shows-saved-entry", entryCommandInput().text === "my-locker --now" && entryDialog.keybindInputText === "Ctrl+Alt+L",
                 {command: entryCommandInput().text, keybind: entryDialog.keybindInputText});
      entryCheck("opening-is-not-an-edit", "", "my-locker --now", "Ctrl+Alt+L");
      entryButton(entryDialog.contentItem).clicked();
      return true;
    },
    () => entryTab.item._activeDialog === null,
    () => {
      entryCheck("closing-is-not-an-edit", "", "my-locker --now", "Ctrl+Alt+L");
      probeCheck("untouched-settings-are-unchanged", entrySnapshot() === entryBaseline, entrySnapshot());
      return entryOpen();
    },
    () => entryDialog.opened,
    () => {
      const input = entryCommandInput();
      input.text = "loaded, not typed";
      entryCheck("assigned-text-is-not-an-edit", "", "my-locker --now", "Ctrl+Alt+L");
      input.text = "typed";
      input.inputItem.textEdited();
      return true;
    },
    () => entrySaved("command") === "typed",
    () => {
      const input = entryCommandInput();
      entryCheck("typing-saves-only-the-command", '{"command":"typed"}', "typed", "Ctrl+Alt+L");
      input.inputItem.textEdited();
      entryCheck("same-text-is-not-an-edit", "", "typed", "Ctrl+Alt+L");
      entryButton(input).clicked();
      return true;
    },
    () => entrySaved("command") === "",
    () => {
      const input = entryCommandInput();
      entryCheck("clearing-saves-only-the-command", '{"command":""}', "", "Ctrl+Alt+L");
      input.text = "typed again";
      input.inputItem.textEdited();
      entryEdits = [];
      entryRecorder().keybindsChanged(["Ctrl+K"]);
      return true;
    },
    () => entrySaved("keybind") === "Ctrl+K",
    () => {
      entryCheck("recording-saves-only-the-shortcut", '{"keybind":"Ctrl+K"}', "typed again", "Ctrl+K");
      // The tab gives an enabled entry without a shortcut its number.
      entryRecorder().keybindsChanged([]);
      return true;
    },
    () => entrySaved("keybind") === "1",
    () => {
      entryCheck("clearing-the-shortcut-keeps-the-command", '{"keybind":""}', "typed again", "1");
      entryTab.active = false;
      return true;
    },
    () => {
      entryCheck("closing-the-tab-is-not-an-edit", "", "typed again", "1");
      return true;
    }
'''

EXPECTED = ['dialog-shows-saved-entry', 'opening-is-not-an-edit', 'closing-is-not-an-edit',
            'untouched-settings-are-unchanged', 'assigned-text-is-not-an-edit', 'typing-saves-only-the-command',
            'same-text-is-not-an-edit', 'clearing-saves-only-the-command', 'recording-saves-only-the-shortcut',
            'clearing-the-shortcut-keeps-the-command', 'closing-the-tab-is-not-an-edit']

if __name__ == '__main__':
    raise SystemExit(run_probe(probe_arguments(__doc__), STEPS, EXPECTED, members=MEMBERS,
                               imports='import qs.Modules.Panels.Settings.Tabs.SessionMenu\n'))
