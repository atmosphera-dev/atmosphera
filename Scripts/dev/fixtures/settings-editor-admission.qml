import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Settings
import qs.Scripts.dev.fixtures
import qs.Services.UI

// Input that isn't saved stays when another Settings page is asked for. Every
// case drives the real window, page and editor.
ShellRoot {
  id: root

  // The output that the saved lists of a monitor are for
  readonly property string output: Quickshell.env("ADMISSION_OUTPUT")
  property var editor: null

  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    onLoaded: steps.start(root.plan())
    sourceComponent: SettingsPanelWindow {}
  }

  FixtureSteps {
    id: steps
  }

  function find(object: var, matches: var, seen: var): var {
    if (!object || seen.has(object))
      return null;
    seen.add(object);
    if (matches(object))
      return object;
    const inside = Array.from(object.data ?? []).concat(object.contentItem ?? []);
    for (const child of inside) {
      const found = find(child, matches, seen);
      if (found)
        return found;
    }
    return null;
  }

  function content(): var {
    return find(SettingsPanelService.settingsWindow?.contentItem ?? null, item => "activeTabContent" in item, new Set());
  }

  function inPage(matches: var): var {
    return find(content()?.activeTabContent ?? null, matches, new Set());
  }

  function tab(): int {
    return content()?.tabsModel[content().currentTabIndex]?.id ?? -1;
  }

  function subTab(): int {
    return inPage(item => item.objectName === "NTabBar")?.currentIndex ?? -1;
  }

  function open(tab: int, subTab: int): bool {
    return SettingsPanelService.openToTab(tab, subTab, null) !== false;
  }

  function typed(text: string): bool {
    return find(editor.contentItem, item => item.inputItem !== undefined && item.text === text, new Set()) !== null;
  }

  // Whether the editor's save still runs, which takes seconds on a busy machine
  function saving(): bool {
    return editor?.busy === true || editor?.saveBusy === true;
  }

  function step(name: string, act: var, until: var, settle: int): var {
    return {
      name: name,
      act: act,
      until: until,
      settle: settle,
      busy: saving,
      detail: () => [tab(), subTab(), editor?.visible ?? null, editor?.discardPending ?? null]
  };
  }

    // Command editors keep a draft until Save.
    function draftCases(name: string, page: int, sub: int, isOwner: var, args: var, change: var, current: var): var {
    const owner = () => inPage(isOwner);
    const popup = () => find(owner(), item => item.openEditor !== undefined, new Set());
    const edit = () => owner().openEdit(...args);
    const stays = text => editor.visible && typed(text) && tab() === page && subTab() === sub;
    let before = null;
    let asked = null;
    return [step(name + ": the page opens", () => open(page, sub), () => tab() === page && subTab() === sub && popup() !== null, 0), step(name + ": an unchanged editor closes for the next page", () => {
    before = current();
    editor = popup();
    edit();
    if (!editor.visible)
    throw new Error("the editor didn't open");
    open(SettingsPanel.Tab.Audio, 0);
  }, () => tab() === SettingsPanel.Tab.Audio, 0), step(name + ": the page opens again", () => open(page, sub), () => tab() === page && subTab() === sub && popup() !== null, 0), step(name + ": changed text refuses another page", () => {
    editor = popup();
    edit();
    change("typed text");
    asked = open(SettingsPanel.Tab.Audio, 0);
  }, () => asked === false && stays("typed text") && editor.discardPending, 5), step(name + ": and another part of the page", () => {
    editor.keepEditing();
    inPage(item => item.objectName === "NTabBar").requestIndex(0);
  }, () => stays("typed text") && editor.discardPending, 5), step(name + ": and closing Settings", () => {
    editor.keepEditing();
    SettingsPanelService.closeWindow();
  }, () => SettingsPanelService.settingsWindow.visible && stays("typed text") && editor.discardPending, 5), step(name + ": hiding it without asking brings it back", () => {
    editor.keepEditing();
    editor.close();
  }, () => stays("typed text") && editor.discardPending, 5), step(name + ": discarding lets the next page open and saves nothing", () => {
    editor.confirmDiscard();
    open(SettingsPanel.Tab.Audio, 0);
  }, () => tab() === SettingsPanel.Tab.Audio && current() === before, 0), step(name + ": the page opens once more", () => open(page, sub), () => tab() === page && subTab() === sub && popup() !== null, 0), step(name + ": a save on its way holds the page until it's done", () => {
    editor = popup();
    edit();
    change("true # saved");
    find(editor.contentItem, item => item.text === I18n.tr("common.save") && "outlined" in item, new Set()).clicked();
    asked = open(SettingsPanel.Tab.Audio, 0);
  }, () => asked === false && !editor.visible && current().includes("true # saved") && tab() === page, 0), step(name + ": then the next page opens", () => open(SettingsPanel.Tab.Audio, 0), () => tab() === SettingsPanel.Tab.Audio, 0), step(name + ": and the page once more", () => open(page, sub), () => tab() === page && subTab() === sub && popup() !== null, 0),
    step(name + ": a page that goes away by itself leaves nothing behind", () => {
    editor = popup();
    edit();
    change("typed text");
    editor = null;
    content().openTab(SettingsPanel.Tab.Audio, 0);
  }, () => tab() === SettingsPanel.Tab.Audio && open(SettingsPanel.Tab.Display, 0) && current().includes("true # saved"), 5)];
  }

    // Widget dialogs save each change shortly after it is made
    function widgetCases(name: string, page: int, sub: int, section: string, onScreen: bool, field: string, row: var, replace: var): var {
    const list = () => inPage(item => item.openWidgetSettings !== undefined && item.sectionId === section && (onScreen ? item.screen?.name === output : !item.screen));
    const openDialog = () => {
    list().openWidgetSettings(0, row());
    editor = list()._activeDialog;
  };
    let asked = null;
    return [step(name + ": the page opens", () => open(page, sub), () => tab() === page && (sub < 0 || subTab() === sub) && list() !== null, 0), step(name + ": the dialog opens", openDialog, () => editor.opened, 0), step(name + ": an unchanged dialog closes for the next page", () => open(SettingsPanel.Tab.Audio, 0), () => tab() === SettingsPanel.Tab.Audio,
    0), step(name + ": the page opens again", () => open(page, sub), () => tab() === page && list() !== null, 0), step(name + ": the dialog opens again", openDialog, () => editor.opened, 0), step(name + ": a change that isn't saved yet refuses another page", () => {
    const fields = {};
    fields[field] = "saved";
    editor.queueSettings(fields);
    asked = open(SettingsPanel.Tab.Audio, 0);
  }, () => asked === false && tab() === page && list()._activeDialog === null && row()[field] === "saved", 0), step(name + ": then the next page opens", () => open(SettingsPanel.Tab.Audio, 0), () => tab() === SettingsPanel.Tab.Audio, 0), step(name + ": the page opens once more", () => open(page, sub), () => tab() === page && list() !== null, 0), step(name + ": the dialog opens once more",
    openDialog, () => editor.opened, 0), step(name + ": a change that can't be saved stays", () => {
    replace();
    const fields = {};
    fields[field] = "lost";
    editor.queueSettings(fields);
    open(SettingsPanel.Tab.Audio, 0);
  }, () => editor.saveFailed && editor.visible && tab() === page && open(SettingsPanel.Tab.Audio, 0) === false, 0), step(name + ": until it is discarded", () => {}, () => {
    if (editor.saveBusy)
    return false;
    editor.requestDiscard();
    editor.confirmDiscard();
    return open(SettingsPanel.Tab.Audio, 0) && tab() === SettingsPanel.Tab.Audio && row()[field] !== "lost";
  }, 0)];
  }

    function clock(field: string): var {
    const row = {
    id: "Clock"
  };
    row[field] = "theirs";
    return row;
  }

    function plan(): var {
    const Tab = SettingsPanel.Tab;
    const data = Settings.data;
    const setText = text => editor.setValue(text);
    const setCommand = text => editor.setValue({
    name: "entry",
    timeout: 60,
    command: text,
    resumeCommand: ""
  });
    const older = item => item.openEdit !== undefined && item.renderHandlerRow === undefined && item.renderListenerRow === undefined;
    const hook = key => ["Label", "", "", key, () => {}];
    let all = [step("Settings open", () => open(Tab.General, 0), () => tab() === Tab.General, 0)];
    all = all.concat(draftCases("hook handler", Tab.Hooks, 1, item => item.renderHandlerRow !== undefined, hook("suspendAction"), setText, () => data.hooks.handlers.suspendAction.command));
    all = all.concat(draftCases("hook listener", Tab.Hooks, 2, item => item.renderListenerRow !== undefined, hook("startup"), setText, () => data.hooks.listeners.startup));
    all = all.concat(draftCases("older hook", Tab.Hooks, 3, older, hook("hooks.session"), setText, () => data.hooks.session));
    all = all.concat(draftCases("idle command", Tab.Idle, 1, item => item.createEntryEditor !== undefined, [0], setCommand, () => data.idle.customCommands));
    all = all.concat(widgetCases("bar widget", Tab.Bar, 1, "left", false, "formatHorizontal", () => data.bar.widgets.left[0], () => {
    data.bar.widgets.left = [clock("formatHorizontal")];
  }));
    all = all.concat(widgetCases("monitor bar widget", Tab.Bar, 3, "left", true, "formatHorizontal", () => data.bar.screenOverrides[0].widgets.left[0], () => {
    data.bar.screenOverrides = [
    {
    name: output,
    enabled: true,
    widgets: {
    left: [clock("formatHorizontal")],
    center: [],
    right: []
  }
  }
    ];
  }));
    all = all.concat(widgetCases("control center shortcut", Tab.ControlCenter, 2, "left", false, "icon", () => data.controlCenter.shortcuts.left[0], () => {
    data.controlCenter.shortcuts.left = [
    {
    id: "CustomButton",
    icon: "theirs"
  }
    ];
  }));
    return all.concat(widgetCases("desktop widget", Tab.DesktopWidgets, -1, output, true, "customFont", () => data.desktopWidgets.monitorWidgets[0].widgets[0], () => {
    data.desktopWidgets.monitorWidgets = [
    {
    name: output,
    widgets: [clock("customFont")]
  }
    ];
  }));
  }
  }
