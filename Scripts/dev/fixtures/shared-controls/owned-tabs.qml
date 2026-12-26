import QtQuick
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Modules.Panels.Settings.Bar.WidgetSettings
import qs.Modules.Panels.Settings.Tabs
import qs.Modules.Panels.Settings.Tabs.About
import qs.Modules.Panels.Settings.Tabs.Audio
import qs.Modules.Panels.Settings.Tabs.Bar
import qs.Modules.Panels.Settings.Tabs.ColorScheme
import qs.Modules.Panels.Settings.Tabs.Connections
import qs.Modules.Panels.Settings.Tabs.ControlCenter
import qs.Modules.Panels.Settings.Tabs.Display
import qs.Modules.Panels.Settings.Tabs.Dock
import qs.Modules.Panels.Settings.Tabs.Hooks
import qs.Modules.Panels.Settings.Tabs.Idle
import qs.Modules.Panels.Settings.Tabs.Launcher
import qs.Modules.Panels.Settings.Tabs.LockScreen
import qs.Modules.Panels.Settings.Tabs.Notifications
import qs.Modules.Panels.Settings.Tabs.Osd
import qs.Modules.Panels.Settings.Tabs.Plugins
import qs.Modules.Panels.Settings.Tabs.Region
import qs.Modules.Panels.Settings.Tabs.SessionMenu
import qs.Modules.Panels.Settings.Tabs.SystemMonitor
import qs.Modules.Panels.Settings.Tabs.UserInterface
import qs.Modules.Panels.Settings.Tabs.Wallpaper
import qs.Services.UI
import qs.Widgets

// A tab bar shows the index of its host and asks for another one. Every page with
// tabs opens each of them, by pointer and by a request that must not animate.
ShellRoot {
  id: root
  property int current: 0
  property bool admits: true
  property bool accepts: true
  property var said: []

  function say(text) {
    said = said.concat(text);
  }

  component Host: Item {
    default property Component page
  }

  Item {
    id: pages
    Host {
      objectName: "General"
      GeneralTab {}
    }
    Host {
      objectName: "About"
      AboutTab {}
    }
    Host {
      objectName: "Audio"
      AudioTab {}
    }
    Host {
      objectName: "Bar"
      BarTab {}
    }
    Host {
      objectName: "ColorScheme"
      ColorSchemeTab {
        screen: Quickshell.screens[0]
      }
    }
    Host {
      objectName: "Connections"
      ConnectionsTab {}
    }
    Host {
      objectName: "ControlCenter"
      ControlCenterTab {}
    }
    Host {
      objectName: "Display"
      DisplayTab {}
    }
    Host {
      objectName: "Dock"
      DockTab {}
    }
    Host {
      objectName: "Hooks"
      HooksTab {}
    }
    Host {
      objectName: "Idle"
      IdleTab {}
    }
    Host {
      objectName: "Launcher"
      LauncherTab {}
    }
    Host {
      objectName: "LockScreen"
      LockScreenTab {}
    }
    Host {
      objectName: "Notifications"
      NotificationsTab {}
    }
    Host {
      objectName: "Osd"
      OsdTab {}
    }
    Host {
      objectName: "Plugins"
      PluginsTab {}
    }
    Host {
      objectName: "Region"
      RegionTab {}
    }
    Host {
      objectName: "SessionMenu"
      SessionMenuTab {}
    }
    Host {
      objectName: "SystemMonitor"
      SystemMonitorTab {}
    }
    Host {
      objectName: "UserInterface"
      UserInterfaceTab {}
    }
    Host {
      objectName: "Wallpaper"
      WallpaperTab {
        screen: Quickshell.screens[0]
      }
    }
    Host {
      objectName: "CustomButton"
      CustomButtonSettings {
        widgetData: ({})
        widgetMetadata: BarWidgetRegistry.widgetMetadata["CustomButton"]
      }
    }
  }

  Window {
    width: 1000
    height: 1000
    visible: true

    Column {
      width: 900
      spacing: 20
      NTabBar {
        id: bar
        width: 900
        currentIndex: root.current
        changeAdmission: () => {
          root.say("asked");
          return root.admits;
        }
        requestIndexChange: index => {
          root.say("index " + index);
          if (!root.accepts)
            return false;
          root.current = index;
        }
        Repeater {
          model: 3
          NTabButton {
            required property int index
            text: "tab " + index
            tabIndex: index
            checked: bar.currentIndex === index
            onClicked: root.say("clicked " + index + " at " + bar.currentIndex)
          }
        }
      }
      Loader {
        id: host
        width: 900
      }
    }

    SharedControlSteps {
      id: steps
      anchors.fill: parent
      z: -1

      function buttons(tabBar) {
        return all(tabBar, item => item.selectTab !== undefined);
      }
      function checked(tabBar) {
        return buttons(tabBar).filter(button => button.checked).map(button => button.tabIndex).join();
      }
      function part(name) {
        return one(host.item, item => item.objectName === name);
      }
      // The highlighted tab, and the pages that can be seen
      function shown() {
        const seen = Array.from(part("NTabView").contentItems).map((page, index) => page.visible ? index : -1).filter(index => index >= 0);
        return checked(part("NTabBar")) + ":" + seen.join();
      }
      function edit(name, act, until, settle) {
        return {
          name: name,
          act: () => {
            root.said = [];
            act();
          },
          settle: settle ?? 1,
          until: until
        };
      }
      function said(text) {
        return root.said.join() === text;
      }
      function pageSteps(name) {
        const page = Array.from(pages.children).find(item => item.objectName === name).page;
        const missing = [];
        let next = 0;
        return [edit(name + " starts on its first tab", () => host.sourceComponent = page, () => shown() === "0:0", 3),
                {
                  name: name + " opens each tab that is clicked",
                  until: () => {
                    // One tab at a time: the last one first shows, then the next is clicked
                    const tabs = buttons(part("NTabBar")).filter(button => button.visible && button.enabled);
                    if (next > 0 && shown() !== tabs[next - 1].tabIndex + ":" + tabs[next - 1].tabIndex)
                      return false;
                    if (next === tabs.length)
                      return tabs.length > 1;
                    click(tabs[next++]);
                    return false;
                  }
                },
                {
                  name: name + " opens a requested tab at once",
                  act: () => {
                    for (const button of [0, 1].map(index => buttons(part("NTabBar"))[index])) {
                      const taken = part("NTabBar").requestIndex(button.tabIndex, null, {
                                                                   animate: false
                                                                 });
                      if (!taken || shown() !== button.tabIndex + ":" + button.tabIndex)
                        throw new Error("asked for " + button.tabIndex + ", taken " + taken + ", shown " + shown());
                    }
                  }
                }
            ];
      }

      Component.onCompleted: run([
                                   {
                                     name: "settings are loaded",
                                     until: () => Settings.isLoaded
                                   },
                                   edit("a click asks, reports the click, then asks for the index", () => click(buttons(bar)[1]), () => said("asked,clicked 1 at 0,index 1") && checked(bar) === "1"), edit("a later index of the host shows too", () => root.current = 2, () => said("") && checked(bar) === "2"), edit("a click on the open tab needs no permission", (
                                                                                                                                                                                                                                                                                                                           ) => click(buttons(bar)[2]), () => said(
                                                                                                                                                                                                                                                                                                                                                                "clicked 2 at 2,index 2")
                                                                                                                                                                                                                                                                                                                                                              && checked(
                                                                                                                                                                                                                                                                                                                                                                bar) === "2"),
                                   edit("without permission nothing is clicked", () => {
                                     root.admits = false;
                                     click(buttons(bar)[0]);
                                   }, () => said("asked") && checked(bar) === "2", 3), edit("an index the host refuses isn't shown", () => {
                                     root.admits = true;
                                     root.accepts = false;
                                     click(buttons(bar)[0]);
                                   }, () => said("asked,clicked 0 at 2,index 0") && checked(bar) === "2", 3), same("and the request says so", () => [bar.requestIndex(0), (root.accepts = true, bar.requestIndex(0)), root.current], [false, true, 0])].concat(Array.from(pages.children).reduce((list, page) => list.concat(pageSteps(page.objectName)), []), [edit(
                                                                                                                                                                                                                                                                                                                                                                  "the bar's widgets tab is open",
                                                                                                                                                                                                                                                                                                                                                                  () => {
                                                                                                                                                                                                                                                                                                                                                                    host.sourceComponent
                                                                                                                                                                                                                                                                                                                                                                        = Array.from(
                                                                                                                                                                                                                                                                                                                                                                          pages.children).find(
                                                                                                                                                                                                                                                                                                                                                                          item => item.objectName
                                                                                                                                                                                                                                                                                                                                                                                  === "Bar").page;
                                                                                                                                                                                                                                                                                                                                                                    click(buttons(
                                                                                                                                                                                                                                                                                                                                                                            part("NTabBar"))[1]);
                                                                                                                                                                                                                                                                                                                                                                  }, () => shown(
                                                                                                                                                                                                                                                                                                                                                                             ) === "1:1"),
                                                                                                                                                                                                                                                                                                                                                                edit("turning the bar off leaves it",
                                                                                                                                                                                                                                                                                                                                                                     () => Settings.data.bar.position
                                                                                                                                                                                                                                                                                                                                                                           = "none", (
                                                                                                                                                                                                                                                                                                                                                                       ) => shown(
                                                                                                                                                                                                                                                                                                                                                                              ) === "0:0"),
                                                                                                                                                                                                                                                                                                                                                                edit("it can't be requested then",
                                                                                                                                                                                                                                                                                                                                                                     () => part(
                                                                                                                                                                                                                                                                                                                                                                             "NTabBar").requestIndex(
                                                                                                                                                                                                                                                                                                                                                                             1, null, {
                                                                                                                                                                                                                                                                                                                                                                               animate: false
                                                                                                                                                                                                                                                                                                                                                                             }), () => shown(
                                                                                                                                                                                                                                                                                                                                                                                         ) === "0:0",
                                                                                                                                                                                                                                                                                                                                                                             3), edit("nor does it come back with the bar",
                                                                                                                                                                                                                                                                                                                                                                                      () => Settings.data.bar.position
                                                                                                                                                                                                                                                                                                                                                                                            = "top", (
                                                                                                                                                                                                                                                                                                                                                                                        ) => shown(
                                                                                                                                                                                                                                                                                                                                                                                               ) === "0:0",
                                                                                                                                                                                                                                                                                                                                                                                        3)]))
    }
  }
}
