import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.MainScreen
import qs.Modules.Panels.Settings
import qs.Scripts.dev.fixtures
import qs.Services.UI

// Every step asks for a page once. The page has to show, whether it was loaded
// before the request or because of it.
ShellRoot {
  id: root

  readonly property bool windowMode: Settings.data.ui.settingsPanelMode === "window"
  readonly property bool panels: Quickshell.env("NAVIGATION_PANELS") === "1"
  // Not the output that a lookup without an output would find
  property var output: null
  property var release: null

  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    onLoaded: steps.start(root.plan())
    sourceComponent: Item {
      Loader {
        active: root.panels
        sourceComponent: AllScreens {}
      }
      SettingsPanelWindow {}
    }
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

  function panel(): var {
    return PanelService.getPanel("settingsPanel", output, false);
  }

  function content(): var {
    if (windowMode)
      return find(SettingsPanelService.settingsWindow.contentItem, item => "activeTabContent" in item, new Set());
    return panel()?._settingsContent ?? null;
  }

  function isOpen(): bool {
    if (windowMode)
      return SettingsPanelService.settingsWindow.visible;
    return PanelService.openedPanel === panel() && panel().isPanelOpen && panel().isPanelVisible;
  }

  function isClosed(): bool {
    if (windowMode)
      return !SettingsPanelService.settingsWindow.visible;
    return !panel().isPanelOpen && !panel().isPanelVisible;
  }

  function part(name: string): var {
    return find(content()?.activeTabContent ?? null, item => item.objectName === name, new Set());
  }

  // Tab, highlighted subtab button, and the subtabs whose page is on screen
  function shown(): var {
    const view = part("NTabView");
    return isOpen() ? [content()?.tabsModel[content().currentTabIndex]?.id ?? null, part("NTabBar")?.currentIndex ?? null, Array.from(view?.contentItems ?? []).map((item, index) => item.visible ? index : -1).filter(index => index >= 0)] : null;
  }

  function shows(tab: int, subTab: int): bool {
    return JSON.stringify(shown()) === JSON.stringify([tab, subTab, [subTab]]);
  }

  function select(tab: int): void {
    content().selectTabIndex(content().tabIndexById(tab));
  }

  function press(key: string): void {
    find(content().activeTabContent, item => item.text === I18n.tr(key) && "outlined" in item, new Set()).clicked();
  }

  function step(name: string, act: var, tab: int, subTab: int): var {
    return {
      name: name,
      act: act,
      until: () => shows(tab, subTab),
      detail: shown
    };
  }

  function close(): var {
    return {
      name: "Settings closes",
      act: () => SettingsPanelService.close(output),
      until: isClosed,
      detail: shown
    };
  }

  function plan(): var {
    const open = (tab, subTab) => () => SettingsPanelService.openToTab(tab, subTab, output);
    const start = {
      name: "two outputs are ready",
      until: () => {
        const screens = Quickshell.screens;
        if (screens.length < 2 || panels && !screens.every(screen => PanelService.getPanel("settingsPanel", screen, false)))
          return false;
        const first = panels ? PanelService.getPanel("settingsPanel").screen : screens[0];
        output = screens.find(screen => screen !== first);
        return SettingsPanelService.settingsWindow !== null;
      },
      detail: () => Quickshell.screens.map(screen => screen.name)
    };
    const both = [start, step("closed Settings open at a subtab of their first tab", open(SettingsPanel.Tab.General, 3), SettingsPanel.Tab.General, 3), step("the next tab doesn't get that subtab", () => select(SettingsPanel.Tab.Audio), SettingsPanel.Tab.Audio, 0), step("an open tab changes its subtab", open(SettingsPanel.Tab.Audio, 1), SettingsPanel.Tab.Audio,
                                                                                                                                                                                                                                                                              1), step("open Settings change tab and subtab", open(SettingsPanel.Tab.General, 2),
                                                                                                                                                                                                                                                                                       SettingsPanel.Tab.General, 2), close(), step(
                    "closed Settings reopen at another subtab of the same tab", open(SettingsPanel.Tab.General, 3), SettingsPanel.Tab.General, 3),
                  {
                    name: "a refused request changes nothing",
                    act: () => {
                      release = SettingsPanelService.registerEditorPresentation(() => false);
                      const refused = SettingsPanelService.openToTab(SettingsPanel.Tab.Audio, 1, output) === false;
                      release();
                      if (!refused)
                        throw new Error("the request was accepted");
                    },
                    until: () => shows(SettingsPanel.Tab.General, 3),
                    detail: shown
                  },
                  step("nor does it come back later", () => select(SettingsPanel.Tab.Audio), SettingsPanel.Tab.Audio, 0), step("a search result opens its subtab", () => SettingsPanelService.openToEntry({
                                                                                                                                                                                                            tab: SettingsPanel.Tab.Hooks,
                                                                                                                                                                                                            subTab: 2,
                                                                                                                                                                                                            labelKey: "panels.hooks.title"
                                                                                                                                                                                                          }, output), SettingsPanel.Tab.Hooks, 2), step("the Idle page opens", open(SettingsPanel.Tab.Idle, 0), SettingsPanel.Tab.Idle, 0), step(
                    "its command notice leads to the hook handlers", () => press("panels.idle.go-to-power-actions"), SettingsPanel.Tab.Hooks, 1), step("the Idle page opens again", open(SettingsPanel.Tab.Idle, 0), SettingsPanel.Tab.Idle, 0), step("its lock note leads to the lock screen page", () => press("panels.idle.lock-external-mode-button"),
                    SettingsPanel.Tab.LockScreen, 0), close()];
    // Bar widgets and cards ask the panel of their output, in window mode too.
    return both.concat(!panels ? [] : [step("the output's panel opens a subtab", () => panel().openToTab(SettingsPanel.Tab.Hooks, 1), SettingsPanel.Tab.Hooks, 1), step("and changes it while open", () => panel().openToTab(SettingsPanel.Tab.General, 3), SettingsPanel.Tab.General, 3), close(), step("a later request for the tab alone starts at its first subtab",
                                                                                                                                                                                                                                                                                                         () => {
                                                                                                                                                                                                                                                                                                           panel().requestedTab = SettingsPanel.Tab.General;
                                                                                                                                                                                                                                                                                                           panel().open();
                                                                                                                                                                                                                                                                                                         }, SettingsPanel.Tab.General, 0)]);
  }
}
