pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Bar
import qs.Modules.Panels.Settings.Bar.WidgetSettings as BarPages
import qs.Modules.Panels.Settings.DesktopWidgets.WidgetSettings as DesktopPages
import qs.Scripts.dev.fixtures
import qs.Services.UI

// Widgets and settings pages whose rows say nothing but their type. No placement
// policy is published here, so the bar reads the rows as they are saved.
ShellRoot {
  id: root

  readonly property var screen: Quickshell.screens[0] ?? null
  readonly property string font: "Fixture Font"
  property var pages: null
  property string saveStatus: ""

  SettingsBootstrap {}

  Window {
    width: 800
    height: 200
    visible: true

    Loader {
      anchors.fill: parent
      active: Settings.isLoaded && root.screen !== null
      sourceComponent: Bar {
        screen: root.screen
      }
      onLoaded: root.begin()
    }
    Item {
      id: scene
      visible: false
    }
  }

  Component {
    id: activeWindowPage
    BarPages.ActiveWindowSettings {
      widgetData: ({
                     id: "ActiveWindow"
                   })
      widgetMetadata: BarWidgetRegistry.widgetMetadata["ActiveWindow"]
    }
  }
  Component {
    id: clockPage
    DesktopPages.ClockSettings {
      widgetMetadata: Object.assign({}, DesktopWidgetRegistry.widgetMetadata["Clock"], {
                                      customFont: root.font
                                    })
    }
  }
  Component {
    id: shortcutPage
    DesktopPages.AppShortcutSettings {
      widgetMetadata: DesktopWidgetRegistry.widgetMetadata["AppShortcut"]
    }
  }

  function row(index: int): var {
    return Settings.getBarWidgetsForScreen(screen.name).left[index];
  }

  function appIcons(item: var, found: var): var {
    if (item.fallbackName !== undefined && item.pixelSize !== undefined)
      found.push(item);
    for (const child of Array.from(item.children ?? []))
      appIcons(child, found);
    return found;
  }

  // Whether each icon of a bar widget is drawn with the theme's colors
  function colored(id: string): var {
    const widget = BarService.lookupWidget(id, screen.name, "left");
    return widget ? appIcons(widget, []).map(icon => icon.layer.enabled) : [];
  }

  // The taskbar also shows this fixture's window, so the number of icons is open.
  function allColored(id: string, expected: bool): bool {
    const icons = colored(id);
    return icons.length > 0 && icons.every(value => value === expected);
  }

  function save(index: int, id: string, value: bool): void {
    saveStatus = "";
    const editor = BarService.createWidgetSettingsEditor(screen.name, "left", index, id);
    editor.submit({
                    colorizeIcons: value
                  }, result => {
                    editor.detach();
                    root.saveStatus = result.status;
                  });
  }

  FixtureSteps {
    id: steps
  }

  function coloringSteps(index: int, id: string): var {
    const step = (name, value) => ({
      name: `${id}: ${name}`,
      act: () => save(index, id, value),
      until: () => saveStatus === "saved" && row(index).colorizeIcons === value && allColored(id, value),
      detail: () => [saveStatus, row(index), colored(id)]
  });
  return [
  {
  name: `${id}: nothing saved is what the registry says`,
  until: () => row(index).id === id && row(index).colorizeIcons === undefined && allColored(id, BarWidgetRegistry.widgetMetadata[id].colorizeIcons),
  detail: () => [row(index), colored(id)]
},
  step("a saved yes colors the icons", true), step("a saved no doesn't", false)];
}

  function begin(): void {
                      steps.start([
                                    {
                                      name: "the settings pages open",
                                      act: () => {
                                        pages = {
                                          activeWindow: activeWindowPage.createObject(scene, {
                                                                                        screen: screen
                                                                                      }),
                                          clock: clockPage.createObject(scene, {
                                                                          widgetData: {
                                                                            id: "Clock"
                                                                          }
                                                                        }),
                                          savedClock: clockPage.createObject(scene, {
                                                                               widgetData: {
                                                                                 id: "Clock",
                                                                                 customFont: ""
                                                                               }
                                                                             }),
                                          shortcut: shortcutPage.createObject(scene, {
                                                                                widgetData: {
                                                                                  id: "AppShortcut"
                                                                                }
                                                                              }),
                                          savedShortcut: shortcutPage.createObject(scene, {
                                                                                     widgetData: {
                                                                                       id: "AppShortcut",
                                                                                       showBackground: true
                                                                                     }
                                                                                   })
                                        };
                                      },
                                      until: () => Object.values(pages).every(page => page !== null)
                                    },
                                    ...coloringSteps(0, "ActiveWindow"), ...coloringSteps(1, "Taskbar"),
                                    {
                                      name: "the page shows the coloring the bar uses",
                                      until: () => pages.activeWindow.valueColorizeIcons === BarWidgetRegistry.widgetMetadata["ActiveWindow"].colorizeIcons
                                    },
                                    {
                                      name: "the desktop clock's page reads the registry's font",
                                      until: () => pages.clock.valueCustomFont === font && pages.savedClock.valueCustomFont === "",
                                      detail: () => [pages.clock.valueCustomFont, pages.savedClock.valueCustomFont]
                    },
                                  {
                                    name: "the shortcut's page shows the background the desktop draws",
                                    until: () => pages.shortcut.valueShowBg === DesktopWidgetRegistry.widgetMetadata["AppShortcut"].showBackground && pages.savedShortcut.valueShowBg,
                                    detail: () => [pages.shortcut.valueShowBg, pages.savedShortcut.valueShowBg]
                    }
                                  ]);
                    }
}
