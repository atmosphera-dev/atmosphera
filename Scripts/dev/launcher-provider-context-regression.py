#!/usr/bin/env python3
"""Guest-only: a plugin provider belongs to the launcher that opened last, until that one closes."""
from qml_probe import bootstrap_fixture
from qml_tree import REPORT, TreeTest, main

UNITS = r'''
  property var events: []
  function provider(extra) {
    return Object.assign({launcher: null,
      onOpened: function () { events.push("opened " + this.launcher); },
      onClosed: function () { events.push("closed " + this.launcher); }}, extra);
  }
  function seen() { const result = events; events = []; return result; }
  Component.onCompleted: {
    const open = new Map();
    const plugin = provider({});
    check("first opening", [Presentations.present(open, plugin, "A"), Presentations.presenter(open, plugin), seen()], [true, "A", ["opened A"]]);
    check("the same opening again", [Presentations.present(open, plugin, "A"), seen()], [false, []]);
    check("another launcher takes over", [Presentations.present(open, plugin, "B"), plugin.launcher, seen()], [true, "B", ["closed A", "opened B"]]);
    check("a late close", [Presentations.retire(open, plugin, "A"), Presentations.presenter(open, plugin), seen()], [false, "B", []]);
    check("reopened", [Presentations.present(open, plugin, "A"), plugin.launcher, seen()], [true, "A", ["closed B", "opened A"]]);
    check("closed", [Presentations.retire(open, plugin, "A"), Presentations.retire(open, plugin, "A"), Presentations.presenter(open, plugin), seen()],
          [true, false, null, ["closed A"]]);

    // Closing the previous presentation hands the provider to a third launcher.
    const nested = provider({onClosed: function () { if (this.launcher === "A") Presentations.present(open, nested, "C"); }});
    Presentations.present(open, nested, "A");
    check("the newest claim wins", [Presentations.present(open, nested, "B"), nested.launcher, seen()], [false, "C", ["opened A", "opened C"]]);

    Presentations.present(open, plugin, "A");
    check("unloaded while open", [Presentations.end(open, plugin), Presentations.presenter(open, plugin), Presentations.retire(open, plugin, "A"), seen()],
          [true, null, false, ["opened A", "closed A"]]);
    check("unloaded while closed", [Presentations.end(open, plugin), seen()], [false, []]);

    const failing = provider({onOpened: function () { events.push("opened"); throw new Error("open"); },
                              onClosed: function () { events.push("closed"); throw new Error("close"); }});
    const report = (callback, error) => events.push(callback + " " + error.message);
    check("an error while opening is reported", [Presentations.present(open, failing, "A", report), Presentations.presenter(open, failing), seen()],
          [true, "A", ["opened", "onOpened open"]]);
    check("a takeover goes on after an error", [Presentations.present(open, failing, "B", report), Presentations.presenter(open, failing), seen()],
          [true, "B", ["closed", "onClosed close", "opened", "onOpened open"]]);
    check("an error while closing is reported", [Presentations.retire(open, failing, "B", report), Presentations.presenter(open, failing), seen()],
          [true, null, ["closed", "onClosed close"]]);
    Presentations.present(open, failing, "A", report);
    seen();
    check("an error while unloading is reported", [Presentations.end(open, failing, report), Presentations.presenter(open, failing), seen()],
          [true, null, ["closed", "onClosed close"]]);
    check("no launcher property and no callbacks", [Presentations.present(open, bare, "A"), Presentations.retire(open, bare, "A")], [true, true]);
    finish();
  }
  QtObject { id: bare }
'''

# Two real launcher cores, as on two screens, and one plugin instance. Each step
# starts when the condition before it holds.
CORES = r'''import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Panels.Launcher
import qs.Services.UI

ShellRoot {
  id: root
''' + REPORT + r'''
  property var events: []
  readonly property var second: other.item
  function owner() { return plugin.launcher === first ? "A" : plugin.launcher && plugin.launcher === second ? "B" : null; }
  function seen() { const result = events; events = []; return result; }
  QtObject {
    id: plugin
    property var launcher: null
    property string name: "Shared"
    property string supportedLayouts: "list"
    property bool handleSearch: true
    function onOpened() { root.events.push("opened " + root.owner()); }
    function onClosed() { root.events.push("closed " + root.owner()); }
    function getResults() { return [{id: "row", name: "shared row", _score: 1, isImage: false, onActivate: () => plugin.launcher.close()}]; }
  }
  Component {
    id: temporary
    QtObject {
      property var launcher: null
      property string name: "Temporary"
      function onOpened() { root.events.push("temporary opened"); }
      function onClosed() { root.events.push("temporary closed"); throw new Error("a plugin's own mistake"); }
    }
  }
  QtObject {
    id: healthy
    property var launcher: null
    property string name: "Healthy"
    function onOpened() { root.events.push("healthy opened"); }
    function onClosed() { root.events.push("healthy closed"); }
  }
  Component {
    id: faulty
    QtObject {
      property var launcher: null
      property string name: "Faulty"
      function onOpened() { root.events.push("faulty opened"); throw new Error("a plugin's own mistake"); }
      function onClosed() { root.events.push("faulty closed"); throw new Error("a plugin's own mistake"); }
    }
  }
  FloatingWindow {
    title: "Provider Context Test"
    implicitWidth: 700
    implicitHeight: 600
    LauncherCore { id: first; anchors.fill: parent; onRequestClose: root.events.push("A asked to close") }
    Loader {
      id: other
      anchors.fill: parent
      sourceComponent: LauncherCore { onRequestClose: root.events.push("B asked to close") }
    }
  }
  property var steps: [
    [() => other.item !== null, () => {
      LauncherProviderRegistry.pluginProviders = {"plugin:shared": true};
      LauncherProviderRegistry.providerInstances = {"plugin:shared": plugin};
      first.isOpen = true;
    }],
    [() => first.openReady, () => {
      check("the first launcher", [owner(), seen()], ["A", ["opened A"]]);
      second.isOpen = true;
    }],
    [() => second.openReady, () => {
      check("the second takes over", [owner(), seen()], ["B", ["closed A", "opened B"]]);
      first.isOpen = false;
      check("the first closes late", [owner(), seen()], ["B", []]);
      first.isOpen = true;
    }],
    [() => first.openReady, () => {
      check("the first is opened again", [owner(), seen()], ["A", ["closed B", "opened A"]]);
      other.active = false;
    }],
    [() => other.item === null, () => {
      check("the second is gone", [owner(), seen()], ["A", []]);
      other.active = true;
    }],
    [() => other.item !== null, () => {
      LauncherProviderRegistry.pluginProviderRegistryUpdated();
      check("a closed launcher learns of the provider", [second.providers.includes(plugin), owner(), seen()], [true, "A", []]);
      first.setSearchText("shared");
      first.selectedIndex = first.results.findIndex(item => item.name === "shared row");
      first.activate();
      check("the row's action reaches the open launcher", seen(), ["A asked to close"]);

      const extra = temporary.createObject(root);
      LauncherProviderRegistry.pluginProviders = {"plugin:shared": true, "plugin:extra": true};
      LauncherProviderRegistry.providerInstances = {"plugin:shared": plugin, "plugin:extra": extra};
      LauncherProviderRegistry.pluginProviderRegistryUpdated();
      check("a plugin loaded meanwhile is opened", seen(), ["temporary opened"]);
      LauncherProviderRegistry.unregisterPluginProvider("extra");
      check("and closed when it is unloaded", [seen(), first.providers.length, LauncherProviderRegistry.hasProvider("plugin:extra")],
            [["temporary closed"], second.providers.length, false]);
      first.isOpen = false;
      check("closed once", seen(), ["closed A"]);

      // The launcher learns of the faulty one before the healthy one.
      const providers = {"plugin:shared": plugin, "plugin:faulty": faulty.createObject(root)};
      LauncherProviderRegistry.pluginProviders = {"plugin:shared": true, "plugin:faulty": true};
      LauncherProviderRegistry.providerInstances = providers;
      LauncherProviderRegistry.pluginProviderRegistryUpdated();
      LauncherProviderRegistry.pluginProviders = {"plugin:shared": true, "plugin:faulty": true, "plugin:healthy": true};
      LauncherProviderRegistry.providerInstances = Object.assign({"plugin:healthy": healthy}, providers);
      LauncherProviderRegistry.pluginProviderRegistryUpdated();
      first.isOpen = true;
    }],
    [() => first.openReady, () => {
      check("a plugin's error does not keep the next from opening", seen(), ["opened A", "faulty opened", "healthy opened"]);
      first.isOpen = false;
      check("nor from closing", seen(), ["closed A", "faulty closed", "healthy closed"]);
      first.isOpen = true;
    }],
    [() => first.openReady, () => {
      check("all learn of the next opening", seen(), ["opened A", "faulty opened", "healthy opened"]);
      first.isOpen = false;
    }]
  ]
  Timer {
    interval: 20
    repeat: true
    running: true
    onTriggered: {
      if (steps.length > 0 && steps[0][0]())
        steps.shift()[1]();
      if (steps.length > 0)
        return;
      stop();
      finish();
    }
  }
}
'''


class LauncherProviderContextTest(TreeTest):
    def test_rules(self):
        tree = self.tree()
        tree.product("Services/UI/LauncherPresentations.js")
        tree.shell('import "Services/UI/LauncherPresentations.js" as Presentations', UNITS)
        self.assertShellPasses(tree)

    def test_the_open_launcher_owns_the_provider(self):
        tree = self.tree()
        tree.product_shell()
        tree.write("shell.qml", bootstrap_fixture(CORES))
        self.assertShellPasses(tree, seconds=60, session=True)


if __name__ == "__main__":
    main()
