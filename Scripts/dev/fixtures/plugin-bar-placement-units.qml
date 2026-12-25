import QtQuick
import Quickshell
import qs.Commons
import qs.Services.UI

ShellRoot {
  id: root

  readonly property var first: BarService.barPlacementFor("first")
  readonly property var second: BarService.barPlacementFor("second")
  readonly property var globalEdge: BarService.globalBarEdge

  QtObject {
    id: firstBar
    readonly property QtObject screen: QtObject {
      readonly property string name: "first"
    }
    property bool visible: true
    property string barPosition: "top"
    property real barHeight: 32
    readonly property QtObject widgetLayout: QtObject {
      id: firstLayout
      property bool showCapsule: true
      property bool showOutline: false
    }
  }

  QtObject {
    id: secondBar
    readonly property QtObject screen: QtObject {
      readonly property string name: "second"
    }
    property bool visible: true
    property string barPosition: "left"
    property real barHeight: 57
    readonly property QtObject widgetLayout: QtObject {
      property bool showCapsule: false
      property bool showOutline: true
    }
  }

  function expectPlacement(actual, edge, thickness, step, showCapsule = false, showOutline = false) {
    if (!actual || actual.edge !== edge || actual.thickness !== thickness || actual.showCapsule !== showCapsule || actual.showOutline !== showOutline)
      throw new Error(step + ": " + JSON.stringify(actual));
    if (!Object.isFrozen(actual) || Object.keys(actual).sort().join(",") !== "edge,showCapsule,showOutline,thickness")
      throw new Error(step + ": placement must be a frozen data record");
  }

  function verifyPlacement() {
    expectPlacement(first, "none", 0, "before native registration");
    const firstToken = BarService.registerBarContentWindow(firstBar);
    const secondToken = BarService.registerBarContentWindow(secondBar);
    if (BarService.registerBarContentWindow(secondBar) !== secondToken)
      throw new Error("a repeated registration must keep the same bar");
    expectPlacement(first, "top", 32, "first registered output", true, false);
    expectPlacement(second, "left", 57, "second registered output", false, true);
    firstBar.barPosition = "right";
    firstBar.barHeight = 44;
    expectPlacement(first, "right", 44, "live native geometry", true, false);
    firstLayout.showOutline = true;
    expectPlacement(first, "right", 44, "live capsule settings", true, true);
    firstBar.visible = false;
    expectPlacement(first, "none", 0, "hidden native window");
    expectPlacement(second, "left", 57, "peer unaffected", false, true);
    firstBar.visible = true;
    expectPlacement(first, "right", 44, "shown native window", true, true);
    BarService.unregisterBarContentWindow(firstToken);
    BarService.unregisterBarContentWindow(secondToken);
    expectPlacement(first, "none", 0, "first window removed");
    expectPlacement(second, "none", 0, "one retirement removes a duplicate registration");
    expectPlacement(BarService.barPlacementFor("toString"), "none", 0, "unknown output");
    expectPlacement(BarService.barPlacementFor(""), "none", 0, "no output name");
  }

  function verifyGlobalEdge() {
    if (globalEdge !== "bottom" || Settings.getBarPositionForScreen("first") !== "left")
      throw new Error("configured global bottom must ignore the left output override: " + globalEdge);
    Settings.data.bar.position = "right";
    if (globalEdge !== "right" || Settings.getBarPositionForScreen("first") !== "left")
      throw new Error("global binding must update without changing the left output override: " + globalEdge);
  }

  Component.onCompleted: {
    if (Settings.isLoaded)
      Qt.callLater(run);
  }

  Connections {
    target: Settings
    function onSettingsLoaded() {
      Qt.callLater(root.run);
    }
  }

  function run() {
    try {
      verifyGlobalEdge();
      verifyPlacement();
      console.info("BAR_PLACEMENT_UNITS_PASS");
      Qt.exit(0);
    } catch (error) {
      console.error("BAR_PLACEMENT_UNITS_FAIL:", error.message);
      Qt.exit(1);
    }
  }
}
