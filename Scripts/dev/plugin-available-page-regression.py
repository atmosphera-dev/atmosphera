#!/usr/bin/env python3
"""Guest-only: the Available page builds the rows on screen and looks as if it had built all of them."""
import json

from qml_tree import TreeTest, main

COUNT = 190
NEWER = 3
IMPORTS = """import QtQuick.Controls
import QtQuick.Window
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.Plugins
import qs.Services
import qs.Services.Plugins
import qs.Widgets"""
PAGES = r'''
  readonly property int count: Number(Quickshell.env("COUNT"))
  property int step: 0
  property real kept: 0
  SettingsBootstrap {}
  Window {
    id: surface
    width: 700
    height: 600
    visible: true
    Component.onCompleted: {
      Service.pluginContainer = surface.contentItem;
      Version.init();
    }
    NScrollView {
      id: scroll
      anchors.fill: parent
      horizontalPolicy: ScrollBar.AlwaysOff
      AvailableSubTab {
        id: page
        width: scroll.availableWidth
        Component.onCompleted: if ("viewport" in page)
          page.viewport = Qt.binding(() => scroll.contentItem)
      }
    }
  }
  // The same page with every row, as it was before.
  Window {
    width: 700
    height: 600
    visible: true
    AvailableSubTab {
      id: whole
      width: scroll.availableWidth
    }
  }
  function all(item, test, found = []) {
    for (const child of Array.from(item.children)) {
      if (test(child))
        found.push(child);
      all(child, test, found);
    }
    return found;
  }
  // Each row has one spinner, hidden or not.
  function built(item) {
    return all(item, child => String(child).startsWith("NBusyIndicator") && child.parent.visible).length;
  }
  function named(item, name) {
    return all(item, child => String(child).startsWith("NText_") && child.text === name && child.visible)[0] ?? null;
  }
  function title(number) {
    return "Plugin " + String(number).padStart(3, "0");
  }
  function top(item, number) {
    return named(item, title(number))?.mapToItem(item, 0, 0).y ?? -1;
  }
  function samePlace(number) {
    return top(page, number) >= 0 && top(page, number) === top(whole, number);
  }
  function alike() {
    return page.implicitHeight > 0 && page.implicitHeight === whole.implicitHeight && scroll.contentItem.contentHeight === page.implicitHeight;
  }
  function filter(text, tag) {
    for (const item of [page, whole]) {
      item.pluginSearchText = text;
      item.selectedTag = tag;
    }
  }
  function installButton(number) {
    const row = all(whole, child => "installRequested" in child && child.plugin.name === title(number))[0];
    return row ? all(row, child => child.icon === Icon.download && "tooltipText" in child)[0] ?? null : null;
  }
  // Every step waits for what a user would see; the run ends when one never comes.
  readonly property var steps: [
    ["the catalog is there", () => Service.availablePlugins.length === count && Version.versionKnown && built(whole) === count],
    ["as high as with all rows", () => alike() && page.implicitHeight > 40 * count],
    ["only rows near the view exist", () => built(page) > 0 && built(page) < 40 && samePlace(0)],
    ["go to the end", () => {
      scroll.contentItem.contentY = scroll.contentItem.contentHeight - scroll.contentItem.height;
      return true;
    }],
    ["the last row is where it was", () => built(page) < 40 && samePlace(count - 1) && !named(page, title(0)) && alike()],
    ["go to the middle", () => {
      scroll.contentItem.contentY = kept = Math.round(scroll.contentItem.contentHeight / 2);
      return true;
    }],
    ["the middle row is where it was", () => samePlace(count / 2) && alike()],
    ["a plugin changes its state", () => {
      Service._catalogStateRevision++;
      return true;
    }],
    ["the page stays where it was", () => samePlace(count / 2) && alike() && scroll.contentItem.contentY === kept && built(page) < 40],
    ["search", () => {
      filter("Plugin 077", "");
      return true;
    }],
    ["the found plugin is shown", () => samePlace(77) && alike()],
    ["a filter nothing passes", () => {
      filter("", "downloaded");
      return true;
    }],
    ["the empty message is shown", () => built(page) === 0 && built(whole) === 0 && alike()],
    ["everything again", () => {
      filter("", "");
      return true;
    }],
    ["the rows are back", () => built(whole) === count && built(page) > 0 && alike()],
    ["a plugin for a newer shell says so", () => {
      const number = Number(Quickshell.env("NEWER"));
      const texts = all(whole, child => typeof child.text === "string" && child.text.includes("999.0.0"));
      return texts.length === 1 && texts[0].text.includes(title(number)) && texts[0].width >= texts[0].implicitWidth
          && installButton(number)?.visible === true && installButton(number).enabled;
    }]
  ]
  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      const [name, test] = steps[step];
      if (!test())
        return;
      check(name, true, true);
      if (++step < steps.length)
        return;
      running = false;
      finish();
    }
  }
'''


class AvailablePageTest(TreeTest):
    def catalog(self):
        descriptions = (None, "Short.", "A description that is long enough to need more than one line of this page. " * 3, "Two\nlines",
                        7, "W" * 1000, "W" * 1000 + " and more", "")
        for number in range(COUNT):
            row = {"id": f"p{number:03}", "name": f"Plugin {number:03}", "version": "1.0.0", "author": "Atmosphera <a@example.org>",
                   "official": number % 3 == 0, "tags": ["Fixture"], "lastUpdated": f"{2020 - number}-01-01T00:00:00Z"}
            if descriptions[number % len(descriptions)] is not None:
                row["description"] = descriptions[number % len(descriptions)]
            if number == NEWER:
                row["minAtmospheraVersion"] = "999.0.0"
            yield row

    def test_units(self):
        self.assertUnitsPass("tst_viewport_rows.qml")
        self.assertUnitsPass("tst_plugin_requirement.qml")
        self.assertUnitsPass("tst_plugin_catalog.qml")

    def test_the_page(self):
        tree = self.tree()
        tree.product_shell()
        tree.write("catalog/registry.json", json.dumps({"plugins": list(self.catalog())}))
        source = {"name": "Fixture", "url": f"file://{tree.root}/catalog", "enabled": True}
        tree.write("config/atmosphera/plugins.json", json.dumps({"version": 7, "sources": [source], "states": {}}))
        tree.shell(IMPORTS, PAGES)
        self.assertShellPasses(tree, seconds=45, session=True, COUNT=str(COUNT), NEWER=str(NEWER))


if __name__ == "__main__":
    main()
