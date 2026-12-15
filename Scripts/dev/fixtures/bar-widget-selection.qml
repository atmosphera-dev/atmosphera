pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Bar
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root

  readonly property var screen: Quickshell.screens[0] ?? null
  readonly property string edgeWidget: Quickshell.env("BAR_SELECTION_EDGE_WIDGET")
  readonly property string pluginWidget: "plugin:selection-fixture"
  readonly property string missingWidget: "plugin:selection-missing"
  property var spacer: null
  property string stage: "mount"

  SettingsBootstrap {}

  // Hold the policy publisher non-current. The real store, Bar and
  // PluginInstances must consume unpruned rows in this standalone shell.
  SettingsWidgetPolicies {
    id: policies
    store: Settings.store
    settingsLoaded: false
    pluginService: Service
    pluginRegistry: Registry
  }

  Window {
    id: surface
    width: 800
    height: 200
    visible: true

    Loader {
      anchors.fill: parent
      active: Settings.isLoaded && root.screen !== null
      sourceComponent: Bar {
        screen: root.screen
      }
    }
  }

  Component.onCompleted: {
    Service.pluginContainer = surface.contentItem;
    Registry.init();
  }

  function check(ok, message) {
    if (!ok)
      throw new Error(message);
  }

  function fail(error) {
    console.error("BAR_SELECTION_ASSERT: " + error);
    Qt.exit(2);
  }

  function view(id, section) {
    return BarService.lookupWidget(id, screen.name, section);
  }

  function selectedRows() {
    return Settings.getBarWidgetsForScreen(screen.name);
  }

  function startEdit() {
    check(!policies.isCurrent("bar"), "bar policy must be non-current");
    check(selectedRows().right[0].id === missingWidget && selectedRows().right[1].id === "Spacer", "settings must expose both source rows");
    check(BarService.getWidgetsBySection("right", screen.name).length === 1, "Bar must render only Spacer");
    const before = {
      index: spacer.sectionWidgetIndex,
      id: spacer.widgetSettings.id,
      width: spacer.spacerSize
    };
    const editor = BarService.createWidgetSettingsEditor(screen.name, "right", spacer.sectionWidgetIndex, "Spacer");
    check(editor, "rendered native widget can capture its settings editor");
    stage = "save";
    const submitted = editor.submit({
                                      width: 91
                                    }, result => root.verifyEdit(editor, before, result));
    check(submitted, "native field edit was not queued");
  }

  function verifyEdit(editor, before, result) {
    try {
      editor.detach();
      check(result.status === "saved", "native field save failed: " + JSON.stringify(result));
      const rows = selectedRows().right;
      const after = {
        predecessorWidth: rows[0].width,
        spacerWidth: rows[1].width
      };
      const observation = JSON.stringify({
                                           before: before,
                                           after: after
                                         });
      check(before.index === 1 && before.id === "Spacer" && before.width === 73 && after.predecessorWidth === undefined && after.spacerWidth === 91, "native read/edit targeted the wrong source row: " + observation);
      console.log("BAR_SELECTION_EDIT: " + observation);
      stage = "observe";
    } catch (error) {
      fail(error);
    }
  }

  function verifyRendering(edge, plugin) {
    check(view("Spacer", "right") === spacer && spacer.spacerSize === 91, "field-only edit keeps the delegate and renders its new width");
    check(!BarService.createWidgetSettingsEditor(screen.name, "right", 0, "Spacer"), "editor must reject a cross-type mismatch");
    check(edge.sectionWidgetIndex === 1 && edge.visualWidgetIndex === 0 && edge.widgetSettings.id === edgeWidget, edgeWidget + " retains its source row and visual position");
    const hover = edge.children.find(child => child.anchors?.fill === edge && "acceptedButtons" in child);
    check(hover && edge.pluginApi.theme.marginS > 0 && hover.anchors.leftMargin === -edge.pluginApi.theme.marginS, edgeWidget + " reaches the left edge using visual position");
    check(plugin.sectionWidgetIndex === 0 && plugin.sectionWidgetsCount === 1, "plugin context remains visual");
    check(plugin.pillOppositeDirection, "center pill direction uses the visual ordinal");
    check(plugin.pluginApi.placement.index === 1 && plugin.pluginApi.settingsView.message === "placed", "plugin acquired the authoritative instance row");
    check(view(pluginWidget, "center") === plugin && BarService.getWidgetWithMetadata(pluginWidget, screen.name, "center").index === 1, "plugin registration uses source position");
    const legacy = {
      section: "center",
      sectionWidgetIndex: 1,
      sectionWidgetsCount: 1
    };
    const visual = Object.assign({
                                   visualWidgetIndex: 0
                                 }, legacy);
    check(BarService.getPillDirection(visual) && !BarService.getPillDirection(legacy), "native pill fallback accepts both visual and legacy positions");
    removePredecessor();
  }

  function removePredecessor() {
    // Removing the filtered predecessor changes only the surviving row's source
    // index. Its ID and rendered ordinal stay the same.
    const editor = Settings.createRecordListEditor(["bar", "widgets", "right"], []);
    const edits = [
            {
              op: "remove",
              index: 0
            }
          ];
    stage = "removing";
    check(editor && editor.submit(edits, result => root.saveRemoval(editor, result)), "remove command was not queued");
  }

  function saveRemoval(editor, result) {
    try {
      editor.detach();
      check(result.status === "admitted" && result.refreshState === "current", "remove filtered predecessor");
      Settings.saveSelected([["bar", "widgets", "right"]], function (save) {
        if (save.status === "saved")
          root.stage = "shifted";
        else
          root.fail("save shifted source row: " + save.status);
      });
    } catch (error) {
      fail(error);
    }
  }

  Timer {
    interval: 20
    running: true
    repeat: true
    onTriggered: {
      if (!root.screen)
        return;
      try {
        const current = root.view("Spacer", "right");
        if (root.stage === "mount" && current) {
          root.spacer = current;
          root.startEdit();
        } else if (root.stage === "observe") {
          const edge = root.view(root.edgeWidget, "left");
          const plugin = root.view(root.pluginWidget, "center");
          if (edge && plugin?.pluginApi?.settingsReady)
            root.verifyRendering(edge, plugin);
        } else if (root.stage === "shifted" && current && current !== root.spacer) {
          root.check(current.sectionWidgetIndex === 0 && current.spacerSize === 91, "changed source index rebuilds the delegate");
          root.check(BarService.getWidgetsBySection("right", root.screen.name).length === 1, "old source registration was removed");
          console.log("BAR_SELECTION_PASS: " + root.edgeWidget);
          Qt.exit(0);
        }
      } catch (error) {
        root.fail(error);
      }
    }
  }
  Timer {
    interval: 30000
    running: true
    onTriggered: root.fail("watchdog at stage " + root.stage)
  }
}
