import QtQuick
import Quickshell
import "../../../Helpers/PopupAnchorGeometry.js" as Geometry
import qs.Commons
import qs.Modules.MainScreen
import qs.Services.Plugins

ShellRoot {
  id: root

  property int dispatches: 0
  property bool closedAtDispatch: false

  QtObject {
    id: requester
  }

  QtObject {
    id: replacement
  }

  Item {
    id: sourceView

    Item {
      id: target
      x: 200
      y: 4
      width: 58
      height: 24
    }
  }

  PluginViewPresentation {
    id: host
    view: sourceView
    api: requester
    screen: popup.shellScreen
    barRect: Qt.rect(0, 0, 400, 40)
    barEdge: "top"
    placementKey: "center:0"
  }

  PopupMenuWindow {
    id: popup
    shellScreen: Quickshell.screens[0]
    legacyAvailable: false
  }

  function expect(condition, name) {
    if (!condition) {
      console.error("POPUP_ANCHOR_FAIL:", name);
      Qt.exit(1);
      return false;
    }
    console.info("POPUP_ANCHOR_CASE:", name);
    return true;
  }

  function verifyGeometry() {
    const bar = Qt.rect(0, 0, 200, 40);
    const workArea = Qt.rect(0, 0, 180, 200);
    const expected = Qt.rect(50, 2, 58, 24);
    const origin = Qt.rect(0, 0, 0, 0);
    const invalid = Qt.rect(0, 0, -1, -1);
    const cases = [["fractional shrink", Qt.rect(50, 2, 57.99, 24), true, false, true], ["collapsed pill still has area", Qt.rect(50, 2, 28, 24), true, false, true], ["same-slot reflow", Qt.rect(75, 2, 28, 24), true, false, true], ["zero-width item", Qt.rect(50, 2, 0, 24), true, false, false], ["zero-height item", Qt.rect(50, 2, 28, 0), true, false, false],
                   ["touching bar without overlap", Qt.rect(50, 40, 28, 24), true, false, false], ["inside bar but off work area", Qt.rect(185, 2, 10, 24), true, false, false], ["non-finite coordinate", Qt.rect(Infinity, 2, 28, 24), true, false, false], ["non-finite dimension", Qt.rect(50, 2, NaN, 24), true, false, false], ["missing live rect", null, true,
                                                                                                                                                                                                                                                                                                                                      false, false],
                   ["explicit origin point", origin, true, true, true], ["explicit zero-width rect", Qt.rect(50, 2, 0, 24), true, true, true], ["inclusive point boundary", Qt.rect(180, 40, 0, 0), true, true, true], ["point off bar", Qt.rect(0, 41, 0, 0), true, true, false], ["point off work area", Qt.rect(181, 40, 0, 0), true, true, false],
                   ["invalid mapping is not an origin point", invalid, true, true, false], ["non-bar unchanged", Qt.rect(50, 2, 58, 24), false, false, true], ["non-bar fuzzy equality", Qt.rect(50, 2, 58 + 1e-12, 24), false, false, true], ["non-bar shift", Qt.rect(51, 2, 58, 24), false, false, false], ["non-bar shrink", Qt.rect(50, 2, 57.99, 24), false, false,
                                                                                                                                                                                                                                                                                                               false]];
    return cases.every(([name, live, isBar, isPoint, current]) => expect(Geometry.isAnchorRectCurrent(expected, live, bar, workArea, isBar, isPoint) === current, name));
  }

  function verifyPopup(index) {
    const changes = [
            {
              name: "bar resize and reflow",
              current: true,
              change: () => {
                target.width = 57.99;
                target.x += 15;
                target.width = 28;
              }
            },
            {
              name: "explicit local point",
              current: true,
              change: () => target.width = 28,
              anchor: Qt.point(0, 0)
            },
            {
              name: "bar edge change",
              change: () => host.barEdge = "bottom"
            },
            {
              name: "bar slot change",
              change: () => host.placementKey = "center:1"
            },
            {
              name: "view API replacement",
              change: () => host.api = replacement
            },
            {
              name: "bar item collapsed to zero",
              change: () => target.width = 0
            },
            {
              name: "bar item moved off bar",
              change: () => target.y = 50
            },
            {
              name: "non-bar item shifted",
              edge: "none",
              change: () => target.x += 15
            }
          ];
    if (index === changes.length) {
      console.info("POPUP_ANCHOR_UNITS_PASS");
      Qt.quit();
      return;
    }
    const {
      name,
      change,
      current,
      edge,
      anchor
    } = changes[index];
    host.barEdge = edge ?? "top";
    host.placementKey = "center:0";
    host.api = requester;
    target.x = 200;
    target.y = 4;
    target.width = 58;
    const before = dispatches;
    const admitted = host.showMenu(target, [
                                     {
                                       id: "action",
                                       label: "Fixture action"
                                     }
                                   ], id => {
                                     if (id === "action")
                                       root.dispatches++;
                                     root.closedAtDispatch = !popup.visible;
                                   }, {
                                     kind: "content",
                                     anchor
                                   });
    if (!expect(admitted && popup.ownsPluginMenu(host), name + " opened"))
      return;

    const menu = popup.popupContentItem;
    const {
      x,
      y
    } = menu.anchor.rect;
    change();
    Qt.callLater(() => {
      if (current) {
        if (!expect(popup.ownsPluginMenu(host) && menu.visible && menu.anchor.rect.x === x && menu.anchor.rect.y === y, name + " kept open placement"))
          return;
        menu.triggered("", {
                         pluginId: "action"
                       });
        if (!expect(root.dispatches === before + 1 && root.closedAtDispatch, name + " dispatched after closure"))
          return;
      } else if (!expect(!popup.visible && !menu.visible && root.dispatches === before, name + " invalidated")) {
        return;
      }
      Qt.callLater(root.verifyPopup, index + 1);
    });
  }

  function run() {
    if (verifyGeometry())
      verifyPopup(0);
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
}
