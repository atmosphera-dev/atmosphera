import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Settings
import qs.Scripts.dev.fixtures
import qs.Services.UI

// The real Idle page while the hooks switch is off, on and changed under it.
ShellRoot {
  id: root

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
    for (const child of Array.from(object.data ?? []).concat(object.contentItem ?? [])) {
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

  function shownPage(): var {
    return [content()?.tabsModel[content().currentTabIndex]?.id ?? -1, inPage(item => item.objectName === "NTabBar")?.currentIndex ?? -1];
  }

  function shows(tab: int, subTab: int): bool {
    return JSON.stringify(shownPage()) === JSON.stringify([tab, subTab]);
  }

  function open(tab: int): var {
    return () => SettingsPanelService.openToTab(tab, 0, null);
  }

  function note(): var {
    return inPage(item => item.text === I18n.tr("panels.idle.hooks-off-note"));
  }

  function button(): var {
    return inPage(item => item.text === I18n.tr("panels.idle.hooks-off-button") && "outlined" in item);
  }

  // On screen above the timeouts, and neither greyed out nor cut off
  function noteShows(): bool {
    const text = note();
    const press = button();
    const rows = inPage(item => item.label === I18n.tr("panels.idle.timeouts-label"));
    if (!text?.visible || !press?.visible || !rows)
      return false;
    return text.enabled && press.enabled && text.height > 0 && text.height >= text.contentHeight && !text.truncated && press.x >= text.x + text.width && press.x + press.width <= press.parent.width && text.mapToItem(rows, 0, text.height).y <= 0;
  }

  function noteHidden(): bool {
    return inPage(item => item.label === I18n.tr("panels.idle.timeouts-label")) !== null && note()?.visible === false && button()?.visible === false;
  }

  function facts(): var {
    return [shownPage(), note()?.visible ?? null, note()?.width ?? null, note()?.height ?? null, button()?.x ?? null];
  }

  function step(name: string, act: var, until: var): var {
    return {
      name: name,
      act: act,
      until: until,
      detail: facts
    };
  }

  function plan(): var {
    const Tab = SettingsPanel.Tab;
    const hooks = Settings.data.hooks;
    return [step("with hooks off the Idle page says so", open(Tab.Idle), () => shows(Tab.Idle, 0) && noteShows()), step("also while idle management is off", () => Settings.data.idle.enabled = false, () => !Settings.data.idle.enabled && noteShows()), step("its button leads to the hooks switch", () => button().clicked(), () => shows(Tab.Hooks, 0) && inPage(
                                                                                                                                                                                                                                                                                                                                         item => item.label === I18n.tr(
                                                                                                                                                                                                                                                                                                                                                   "panels.hooks.system-hooks-enable-label"))
                                                                                                                                                                                                                                                                                                                                       ?.checked === false), step(
              "back on the Idle page it is still there", open(Tab.Idle), () => shows(Tab.Idle, 0) && noteShows()), step("turning hooks on takes it away from the open page", () => {
                Settings.data.idle.enabled = true;
                hooks.enabled = true;
              }, noteHidden), step("turning them off brings it back", () => hooks.enabled = false, noteShows), step("a page opened with hooks on has none", () => {
                hooks.enabled = true;
                open(Tab.Audio)();
              }, () => shows(Tab.Audio, 0)), step("and shows the timeouts alone", open(Tab.Idle), () => shows(Tab.Idle, 0) && noteHidden())];
  }
}
