import QtQuick
import Quickshell
import qs.Commons
import qs.Scripts.dev.fixtures
import qs.Services.Plugins
import qs.Services.UI

// Two widgets added right after each other, before the first is saved.
ShellRoot {
  id: root
  property var added: []

  FixtureSteps {
    id: steps
  }

  SettingsBootstrap {}

  Loader {
    active: Settings.isLoaded
    sourceComponent: Item {
      Component.onCompleted: root.begin()
    }
  }

  function desktop(): string {
    return JSON.stringify(DesktopWidgetRegistry.getWidgetsForMonitor("somewhere").map(row => row.tag));
  }
  function add(tag: string): void {
    DesktopWidgetRegistry.addWidget("somewhere", {
                                      id: "Clock",
                                      tag: tag
                                    }, (result, index) => root.added = root.added.concat([[tag, result.status, index]]));
  }
  function inBar(): int {
    return Settings.data.bar.widgets.right.filter(row => row.id === "plugin:small").length;
  }

  function begin(): void {
    steps.start([
                  {
                    name: "both desktop widgets are added, in order, and know their place",
                    act: () => {
                      root.add("first");
                      root.add("second");
                    },
                    until: () => root.desktop() === JSON.stringify(["first", "second"]) && JSON.stringify(root.added) === JSON.stringify([["first", "admitted", 0], ["second", "admitted", 1]]),
                    detail: () => [root.desktop(), root.added]
  },
                {
                  name: "the same plugin widget is added to the bar once",
                  act: () => {
                    Service.addWidgetToBar("plugin:small", "right");
                    Service.addWidgetToBar("plugin:small", "right");
                  },
                  settle: 10,
                  until: () => root.inBar() === 1 && !Settings.createRecordListEditor(["bar", "widgets", "right"], []).waited,
                  detail: () => root.inBar()
                }
                ]);
  }
}
