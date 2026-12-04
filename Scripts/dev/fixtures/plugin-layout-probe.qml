pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Bar
import qs.Modules.Bar.Extras
import qs.Modules.Panels.Plugins
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root

  property bool sawVisibleNativePanel: false
  property bool sawRemovedNativePanel: false

  function recordNativePanelObservation() {
    const panels = Service.pluginSurfaces("layout-fixture").filter(row => row.entryPoint === "panel");
    if (panels.some(row => row.visible && row.status === "instantiated"))
      sawVisibleNativePanel = true;
    if (sawVisibleNativePanel && panels.length === 0)
      sawRemovedNativePanel = true;
  }
  readonly property string key: "layout-fixture"
  readonly property string widget: "plugin:" + key
  readonly property var outputs: [...Quickshell.screens].sort((a, b) => a.name.localeCompare(b.name))
  property var jobs: []
  property var writer: null
  property var context: null
  property var firstView: null
  property var secondView: null
  property var firstLayout: null
  property var replacedView: null
  property var alternate: null
  property string alternatePosition: "right"
  property int alternateIndex: 0
  property int alternateCount: 2

  SettingsBootstrap {}

  Window {
    id: surface
    width: 800
    height: 600
    visible: true

    Item {
      id: bars
      anchors.fill: parent
      Loader {
        anchors.fill: parent
        active: Settings.isLoaded && root.outputs.length === 2
        sourceComponent: Bar {
          screen: root.outputs[0]
        }
      }
      Loader {
        anchors.fill: parent
        active: Settings.isLoaded && root.outputs.length === 2
        sourceComponent: Bar {
          screen: root.outputs[1]
        }
      }
    }

    Loader {
      id: panelLoader
      anchors.fill: parent
      active: Settings.isLoaded && root.outputs.length === 2
      sourceComponent: PluginPanelSlot {
        objectName: "pluginPanel1-" + (screen?.name ?? "unknown")
        screen: root.outputs[1]
        readonly property var modelData: screen
      }
    }
  }

  readonly property var panel: panelLoader.item

  Component {
    id: alternateFactory
    BarWidgetLoader {
      widgetId: root.widget
      widgetScreen: root.outputs[0]
      widgetProps: ({
                      widgetId: root.widget,
                      section: "center",
                      sectionWidgetIndex: root.alternateIndex,
                      sectionWidgetsCount: root.alternateCount
                    })
    }
  }

  Timer {
    interval: 25
    running: true
    repeat: true
    onTriggered: {
      const pending = root.jobs;
      root.jobs = [];
      for (const job of pending) {
        try {
          if (job.test())
            job.resolve();
          else if (Date.now() >= job.end)
            job.reject(new Error("waiting for " + job.label));
          else
            root.jobs.push(job);
        } catch (error) {
          job.reject(error);
        }
      }
    }
  }

  function waitFor(test, label) {
    return new Promise((resolve, reject) => jobs.push({
                                                        test,
                                                        label,
                                                        resolve,
                                                        reject,
                                                        end: Date.now() + 5000
                                                      }));
  }

  function check(ok, message) {
    if (!ok)
      throw new Error(message);
  }

  function view(outputIndex, id, section, index) {
    return BarService.lookupWidget(id, outputs[outputIndex].name, section, index);
  }

  function checkBar(item, side, density, thickness, capsule, tooltip) {
    const layout = item.observedLayout;
    const vertical = side === "left" || side === "right";
    check(layout && item.layoutAtCompletion === layout, "lookup unavailable during widget construction");
    check(layout.barPosition === side && layout.barIsVertical === vertical && layout.barDensity === density, "wrong bar edge, orientation or density: " + side);
    check(layout.barHeight === thickness && layout.capsuleHeight === capsule, "wrong bar/capsule size: " + side);
    check(item.hoverSide === tooltip && item.pointSize === layout.barFontSize && item.pointSize > 0, "hover direction or font binding: " + side);
    check((vertical ? item.capsule.width : item.capsule.height) === capsule, "rendered capsule cross-axis size: " + side);
    check((vertical ? item.hitArea.width : item.hitArea.height) === thickness, "extended hit area: " + side);
    check(layout.availableWidth === item.screen.width - 18 && layout.showOutline && layout.showCapsule && item.capsule.border.width === Style.capsuleBorderWidth, "width or capsule chrome");
  }

  function saveCapturedWriter() {
    return new Promise((resolve, reject) => {
      writer.pluginSettings.message = "retained";
      if (!writer.saveSettings(result => {
        if (result.status === "saved" && result.publications.some(publication => publication.sourceId === "bar" && publication.success))
          resolve();
        else
          reject(new Error("retained writer did not save: " + JSON.stringify(result)));
      }))
        reject(new Error("retained writer was refused after view replacement"));
    });
  }

  function retireWriter() {
    const selected = PluginInstances.address(writer.placement);
    const editor = Settings.createRecordListEditor(selected.path, selected.entry.slice(0, -1));
    return new Promise((resolve, reject) => {
      if (!editor || !editor.submit([
                                      {
                                        op: "remove",
                                        index: 0
                                      }
                                    ], result => {
                                      editor.detach();
                                      if (result.status === "admitted" && result.refreshState === "current")
                                        resolve();
                                      else
                                        reject(new Error("native placement removal failed"));
                                    }))
        reject(new Error("native placement removal not queued"));
    });
  }

  Component.onCompleted: {
    Service.pluginContainer = surface.contentItem;
    waitFor(() => outputs.length === 2 && view(0, widget, "center", 0)?.pluginApi?.settingsReady && view(1, widget, "center", 0)?.pluginApi?.settingsReady && view(0, "Spacer", "left", 0), "core and both plugin views").then(() => {
      firstView = view(0, widget, "center", 0);
      secondView = view(1, widget, "center", 0);
      writer = firstView.pluginApi;
      context = writer.settingsContext;
      check(writer === secondView.pluginApi && writer.placement.list === "global" && writer.placement.index === 0, "shared output placement changed API identity");
      check(context.current() && context.settingsView.message === "placed", "native placement not ready");
      console.log("LAYOUT_PASS: legacy owner shared by both outputs");
      check(typeof writer.layoutFor === "function", "placed API has no layoutFor");
      firstLayout = firstView.observedLayout;
      checkBar(firstView, "top", "mini", 21, 19, "bottom");
      checkBar(secondView, "left", "spacious", 49, 33, "right");
      const core = view(0, "Spacer", "left", 0);
      checkBar(core, "top", "mini", 21, 19, "bottom");
      check(!core.pluginApi.pluginId && core.observedLayout !== firstLayout && writer.layoutFor(bars) === null, "core identity or outside-host lookup");
      if (Quickshell.env("M8_NATIVE_INVENTORY") === "1") {
        if (typeof Service.pluginSurfaces !== "function") {
          console.log("M8_MISSING|native panel inventory unavailable");
          Qt.exit(3);
          return new Promise(function leaving() {});
        }
        const rows = Service.pluginSurfaces("layout-fixture");
        const barRows = rows.filter(row => row.entryPoint === "barWidget");
        const places = [];
        for (const [output, screen] of outputs.entries()) {
          for (const index of [0, 1]) {
            const item = view(output, widget, "center", index);
            check(item?.visible && item.opacity > 0, "fixture bar placement is visible on " + screen.name + " at " + index);
            places.push([screen.name, item.observedLayout.barPosition, index]);
          }
        }
        check(barRows.length === places.length && new Set(barRows.map(row => row.viewId)).size === places.length, "inventory contains one row per native bar placement");
        for (const [output, edge, index] of places) {
          const matching = barRows.filter(row => row.hostKind === "bar" && row.hostId === "bar:" + output && row.visible && row.status === "instantiated" && row.revisionId === writer.pluginDir && row.placement.output === output && row.placement.edge === edge && row.placement.section === "center" && row.placement.index === index);
          check(matching.length === 1, "inventory identifies the visible native bar placement on " + output + " at " + index);
        }
        check(!rows.some(row => row.entryPoint === "panel"), "compiled panel is not an open surface");
        Service.pluginSurfacesChanged.connect(root.recordNativePanelObservation);
      }
      check(writer.openPanel(outputs[1]), "cross-output panel request failed");
      return waitFor(() => panel.pluginInstance && panel.isPanelVisible, "cross-output panel");
    }).then(() => {
      const item = panel.pluginInstance;
      const layout = item.observedLayout;
      check(item.pluginApi === writer && panel.currentPluginApi === writer && writer.panelOpenScreen === outputs[1], "panel owner does not match opener");
      if (Quickshell.env("M8_NATIVE_INVENTORY") === "1") {
        const rows = Service.pluginSurfaces("layout-fixture").filter(row => row.entryPoint === "panel");
        check(rows.length === 1 && rows[0].hostKind === "panel" && rows[0].visible && rows[0].revisionId === writer.pluginDir && rows[0].status === "instantiated", "inventory reports the open panel and its actual revision");
      }
      check(layout && item.layoutAtCompletion === layout && layout.workArea === item.panelWorkArea && layout.workArea.width > 0, "panel work area at completion");
      check(layout.barPosition === "left" && layout.capsuleHeight === 33 && layout.tooltipDirection === "right" && firstLayout.barPosition === "top", "panel borrowed opener layout");
      check(Settings.setScreenOverride(outputs[0].name, "position", "bottom"), "horizontal same-axis edit not queued");
      return waitFor(() => firstLayout.barPosition === "bottom", "horizontal same-axis change");
    }).then(() => {
      check(Settings.setScreenOverride(outputs[1].name, "position", "right"), "vertical same-axis edit not queued");
      return waitFor(() => secondView.observedLayout.barPosition === "right", "vertical same-axis change");
    }).then(() => {
      check(view(0, widget, "center", 0) === firstView && view(1, widget, "center", 0) === secondView, "same-axis change replaced a widget");
      checkBar(firstView, "bottom", "mini", 21, 19, "top");
      checkBar(secondView, "right", "spacious", 49, 33, "left");
      check(panel.pluginInstance.observedLayout.tooltipDirection === "left", "open panel layout stayed stale");
      check(writer.closePanel(outputs[1]), "same owner could not close its panel");
      if (Quickshell.env("M8_NATIVE_INVENTORY") === "1") {
        return waitFor(() => !Service.pluginSurfaces("layout-fixture").some(row => row.entryPoint === "panel"), "closed panel removed from inventory").then(() => {
          check(sawVisibleNativePanel && sawRemovedNativePanel, "native panel open and close deliver inventory change signals");
          Service.pluginSurfacesChanged.disconnect(root.recordNativePanelObservation);
          console.log("M8_PASS|native-panel-inventory");
          check(Settings.setScreenOverride(outputs[0].name, "density", "comfortable"), "density edit not queued");
          return waitFor(() => firstLayout.barDensity === "comfortable", "active density update");
        });
      }
      check(Settings.setScreenOverride(outputs[0].name, "density", "comfortable"), "density edit not queued");
      return waitFor(() => firstLayout.barDensity === "comfortable", "active density update");
    }).then(() => {
      const font = firstView.pointSize;
      Settings.data.bar.fontScale = 1.35;
      return waitFor(() => firstView.pointSize > font, "active font scale update");
    }).then(() => {
      checkBar(firstView, "bottom", "comfortable", 37, 29, "top");
      check(Settings.setScreenOverride(outputs[0].name, "position", "left"), "axis edit not queued");
      return waitFor(() => {
        const item = view(0, widget, "center", 0);
        return item && item !== firstView && item.observedLayout?.barPosition === "left";
      }, "real bar replaced its horizontal delegate");
    }).then(() => {
      replacedView = view(0, widget, "center", 0);
      checkBar(replacedView, "left", "comfortable", 39, 29, "right");
      check(replacedView.pluginApi === writer && writer.settingsContext === context && context.current(), "view replacement changed the captured writer");
      return saveCapturedWriter();
    }).then(() => {
      check(context.settingsView.message === "retained" && view(1, widget, "center", 1).pluginApi.settingsView.message === "sibling", "save targeted another placement");
      alternate = alternateFactory.createObject(surface.contentItem);
      alternate.hostLayout = Qt.binding(() => ({
        barPosition: root.alternatePosition,
        barDensity: "compact",
        barHeight: 27,
        capsuleHeight: 23,
        barFontSize: 10,
        availableWidth: root.outputs[0].width - 18,
        showOutline: true,
        showCapsule: true,
        capsuleBorderWidth: Style.capsuleBorderWidth
      }));
      return waitFor(() => view(0, widget, "center", 0)?.parent?.parent === alternate, "same-screen second host");
    }).then(() => {
      const item = view(0, widget, "center", 0);
      const layout = item.observedLayout;
      checkBar(item, "right", "compact", 27, 23, "left");
      check(item.screen === replacedView.screen && item.pluginApi === writer && layout.pillOppositeDirection && replacedView.observedLayout.barPosition === "left" && writer.layoutFor(replacedView) !== layout, "parallel host changed settings ownership or reused its layout");
      alternateIndex = 1;
      check(!layout.pillOppositeDirection, "center index did not update direction");
      alternateCount = 3;
      check(layout.pillOppositeDirection, "center count did not update direction");
      alternatePosition = "none";
      check(layout.barPosition === "none" && !layout.barIsVertical && layout.barHeight === 0 && layout.capsuleHeight === 0 && layout.barFontSize === 0 && layout.availableWidth === 0 && layout.tooltipDirection === "bottom" && !layout.showCapsule && !layout.showOutline && layout.capsuleBorderWidth === 0 && !layout.pillOppositeDirection, "no-bar defaults");
      alternate.destroy();
      return retireWriter();
    }).then(() => waitFor(() => !context.current() && view(1, widget, "center", 0)?.pluginApi?.settingsReady, "retirement and replacement of captured writer")).then(() => {
      const remaining = view(1, widget, "center", 0);
      check(remaining.pluginApi.settingsContext !== context && remaining.pluginApi.settingsView.message === "sibling" && Object.keys(context.settingsView).length === 0, "retired writer adopted a replacement placement");
      console.log("LAYOUT_PASS: all");
      Qt.quit();
    }).catch(error => {
      console.error("LAYOUT_FAIL: " + error);
      Qt.exit(2);
    });
  }
}
