import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.MainScreen
import qs.Modules.Panels.Settings
import qs.Scripts.dev.fixtures
import qs.Services.UI

// Settings pages act on the output their host is on, and follow it when it moves.
ShellRoot {
  id: root

  property QtObject host: left
  readonly property var window: SettingsPanelService.settingsWindow
  readonly property var consumers: ["ColorSchemeTab", "ColorsSubTab", "ColorCustomizer", "WallpaperTab", "GeneralSubTab", "LookAndFeelSubTab", "SystemMonitorTab"]

  QtObject {
    id: left
    readonly property string name: "left"
  }
  QtObject {
    id: right
    readonly property string name: "right"
  }

  SettingsBootstrap {}

  Loader {
    id: shell
    active: Settings.isLoaded
    onLoaded: root.begin()
    sourceComponent: Item {
      property alias content: movableContent
      AllScreens {}
      SettingsPanelWindow {}
      // Stands in for a host that moves between two outputs
      SettingsContent {
        id: movableContent
        width: 840
        height: 910
        screen: root.host
      }
    }
  }

  FixtureSteps {
    id: steps
  }

  function collect(object: var, matches: var, found: var): var {
    if (!object)
      return found;
    if (matches(object))
      found.push(object);
    const children = object.data ?? [];
    for (let i = 0; i < children.length; ++i)
      collect(children[i], matches, found);
    return found;
  }

  function outputs(page: var): var {
    const result = {};
    for (const object of collect(page, item => consumers.some(name => String(item).startsWith(name + "_")), []))
      result[String(object).split("_")[0]] = object.screen?.name ?? null;
    return result;
  }

  function allOn(page: var, name: string, expected: var): bool {
    const found = outputs(page);
    return expected.every(consumer => found[consumer] === name);
  }

  function windowContent(): var {
    return collect(window.contentItem, item => "activeTabContent" in item, [])[0] ?? null;
  }

  function begin(): void {
    const content = shell.item.content;
    const pages = [["ColorSchemeTab", "ColorsSubTab", "ColorCustomizer"], ["WallpaperTab", "GeneralSubTab", "LookAndFeelSubTab"], ["SystemMonitorTab", "GeneralSubTab"]];
    const tabs = [SettingsPanel.Tab.ColorScheme, SettingsPanel.Tab.Wallpaper, SettingsPanel.Tab.System];
    content.initialize();
    const moves = [];
    tabs.forEach((tab, index) => {
      const detail = () => outputs(content.activeTabContent);
      moves.push({
                   name: pages[index][0] + " opens on its host's output",
                   act: () => {
                     host = left;
                     content.navigateToTab(tab, -1);
                   },
                   until: () => allOn(content.activeTabContent, "left", pages[index]),
                   detail: detail
                 }, {
                   name: pages[index][0] + " follows its host to another output",
                   act: () => host = right,
                   until: () => allOn(content.activeTabContent, "right", pages[index]),
                   detail: detail
                 });
    });
    steps.start(moves.concat([
                               {
                                 name: "the settings window gives its pages its own output",
                                 act: () => SettingsPanelService.openToTab(SettingsPanel.Tab.Wallpaper, 0),
                                 until: () => window.visible && window.screen && allOn(windowContent()?.activeTabContent, window.screen.name, pages[1]),
                                 detail: () => [window.screen?.name ?? null, outputs(windowContent()?.activeTabContent)]
  },
                             {
                               name: "its wallpaper button opens the selector there",
                               act: () => {
                                 const button = collect(windowContent().activeTabContent, item => item.tooltipText === I18n.tr("tooltips.wallpaper-selector"), [])[0];
                                 button.clicked();
                               },
                               until: () => PanelService.openedPanel?.objectName === "wallpaperPanel-" + window.screen.name,
                               detail: () => PanelService.openedPanel?.objectName ?? null
                             }
                             ]));
  }
}
