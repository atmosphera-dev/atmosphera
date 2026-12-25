#!/usr/bin/env python3
"""Guest-only: a placed plugin whose settings can't be opened shows the failure sign until they can."""
import json

from qml_tree import TreeTest, main

KEY = "abc123:placed"
IMPORTS = """import QtQuick.Window
import qs.Commons
import qs.Modules.Bar.Extras
import qs.Modules.Panels.ControlCenter
import qs.Services.Plugins
import qs.Widgets"""
BODY = r'''
  readonly property string key: "abc123:placed"
  readonly property var props: ({widgetId: "plugin:" + key, section: "left", sectionWidgetIndex: 0, sectionWidgetsCount: 1})
  property var owner: null
  property int step: 0
  property int edits: 0
  SettingsBootstrap {}
  Window {
    id: surface
    width: 400
    height: 200
    visible: true
    Component.onCompleted: Service.pluginContainer = surface.contentItem
    Loader {
      id: bar
      active: root.step > 0
      sourceComponent: BarWidgetLoader {
        widgetId: "plugin:" + root.key
        widgetScreen: Quickshell.screens[0]
        widgetProps: root.props
      }
    }
    Loader {
      id: control
      y: 100
      active: root.step > 0
      sourceComponent: ControlCenterWidgetLoader {
        widgetId: "plugin:" + root.key
        widgetScreen: Quickshell.screens[0]
        listSection: "left"
        widgetProps: root.props
      }
    }
  }
  function view(host) {
    return Array.from(host.item?.children ?? []).find(child => "pluginEntry" in child) ?? null;
  }
  function both(test) {
    return test(bar) && test(control);
  }
  function edit(path, command) {
    const editor = Settings.createRecordListEditor(path, []);
    editor.submit([command], result => {
      editor.detach();
      check("edit of " + path[0], result.status, "admitted");
      edits++;
    });
  }
  function editBoth(command) {
    edit(["bar", "widgets", "left"], command);
    edit(["controlCenter", "shortcuts", "left"], command);
    return true;
  }
  function signs() {
    return both(host => view(host).item instanceof PluginPlaceholder && host.item.visible && host.item.implicitWidth > 0 && host.item.implicitHeight > 0);
  }
  // Never lets a placement open, as while the widget rules are published.
  SettingsWidgetPolicies {
    id: unsettled
    store: Settings.store
    settingsLoaded: false
    pluginService: Service
    pluginRegistry: Registry
  }
  readonly property var endings: ({
    retry: [
      () => {
        PluginInstances.widgetPolicies = unsettled;
        return editBoth({op: "set", index: 0, field: "tag", value: "again"});
      },
      () => edits === 2 && both(host => view(host).pluginEntry === null),
      () => {
        check("the sign stays during the retry", signs(), true);
        PluginInstances.widgetPolicies = null;
        return true;
      },
      () => both(host => view(host).item?.word === "placed" && host.item.visible)
    ],
    disable: [
      () => {
        Service.disablePlugin(key);
        return true;
      },
      () => !Service.getPluginAPI(key) && both(host => view(host).item === null)
    ],
    remove: [
      () => editBoth({op: "remove", index: 0}),
      () => edits === 2 && both(host => view(host).item === null)
    ]
  })
  // Every step waits for what a user would see; the run ends when one never comes.
  readonly property var steps: [
    () => {
      const api = Service.getPluginAPI(key);
      if (!Service.pluginsFullyLoaded || !api?.settingsReady)
        return false;
      owner = api.settingsOwner;
      api.settingsOwner = null;
      return true;
    },
    () => both(host => view(host)?.pluginEntry?.api?.settingsError === "overlay-owner"),
    signs,
    () => {
      Service.getPluginAPI(key).settingsOwner = owner;
      return true;
    },
    ...endings[Quickshell.env("ENDING")]
  ]
  Timer {
    interval: 40
    running: true
    repeat: true
    onTriggered: {
      if (!steps[step]())
        return;
      check("step " + step, true, true);
      if (++step < steps.length)
        return;
      running = false;
      finish();
    }
  }
'''


class PlacementFailureTest(TreeTest):
    def test_units(self):
        self.assertUnitsPass("tst_plugin_placement_failed.qml")

    def test_the_sign_comes_and_goes(self):
        for ending in ("retry", "disable", "remove"):
            with self.subTest(ending=ending):
                self.run_until(ending)

    def run_until(self, ending):
        tree = self.tree()
        tree.product_shell()
        tree.shell(IMPORTS, BODY)
        config = tree.root / "config/atmosphera"
        version = config / "plugins" / KEY / "1.0.0"
        version.mkdir(parents=True)
        rows = [{"id": "plugin:" + KEY}]
        for name, value in {
                "plugins.json": {"version": 7, "sources": [], "states": {KEY: {"enabled": True}}},
                "settings/bar.json": {"widgets": {"left": rows, "center": [], "right": []}},
                "settings/controlCenter.json": {"shortcuts": {"left": rows, "right": []}}}.items():
            (config / name).parent.mkdir(exist_ok=True)
            (config / name).write_text(json.dumps(value))
        (version.parent / ".versions.json").write_text('{"active": "1.0.0", "previous": null}')
        (version / "Widget.qml").write_text('import QtQuick\nItem {\n  property var pluginApi: null\n  property string word: "placed"\n'
                                            "  implicitWidth: 20\n  implicitHeight: 20\n}\n")
        (version / "manifest.json").write_text(json.dumps({
            "id": "placed", "name": "Placed", "version": "1.0.0", "author": "Atmosphera", "description": "fixture",
            "entryPoints": {"barWidget": "Widget.qml", "controlCenterWidget": "Widget.qml"},
            "metadata": {"settingsSchema": {"version": 1, "fields": {}}}}))
        log = self.assertShellPasses(tree, seconds=30, session=True, ENDING=ending)
        for entry in ("barWidget", "controlCenterWidget"):
            self.assertIn(f"{KEY}/{entry}: the settings of this placement can't be opened: overlay-owner", log)


if __name__ == "__main__":
    main()
