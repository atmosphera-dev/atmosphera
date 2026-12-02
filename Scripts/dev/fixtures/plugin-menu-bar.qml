import QtQuick
import Quickshell
import qs.Commons
import qs.Services.UI
import qs.Widgets

Rectangle {
  id: root
  required property var pluginApi
  required property var screen
  readonly property var layout: pluginApi?.layoutFor(root)
  property string site: "bar"
  property string anchorMode: "view"
  property bool contentOnly: false
  property bool largeMenu: false
  property bool iconForms: false
  property real contentPreferredWidth: 240
  property real contentPreferredHeight: 130
  readonly property alias tile: tile
  readonly property alias gestureArea: gestureArea
  readonly property alias panelGear: panelGearButton
  implicitWidth: 75
  implicitHeight: 75
  color: "steelblue"

  property int gestures: 0
  property int gearGestures: 0
  property int builds: 0
  property string selected: ""
  property bool closedAtDispatch: false
  property int selections: 0
  property point lastGesture: Qt.point(0, 0)

  readonly property var fixtureMain: pluginApi?.mainInstance
  function registerView(): void {
    if (site !== "bar" && fixtureMain)
      fixtureMain.views[site] = root;
  }
  Component.onCompleted: registerView()
  onFixtureMainChanged: registerView()

  function requestPanelSettings(closeSource): bool {
    const main = fixtureMain;
    main.panelGearGestures++;
    main.panelGearAdmitted = closeSource ? pluginApi.openSettings(panelGearButton, {
                                                                    closeSource: true
                                                                  }) : pluginApi.openSettings(panelGearButton);
    return main.panelGearAdmitted;
  }

  Item {
    id: tile
    x: 4
    y: 4
    width: 14
    height: 14
  }

  MouseArea {
    id: gestureArea
    anchors.fill: parent
    acceptedButtons: root.site === "desktop" ? Qt.LeftButton : Qt.RightButton | Qt.LeftButton
    onClicked: mouse => {
      if ((root.site === "desktop" && mouse.x > width / 2) || (root.site !== "desktop" && mouse.button === Qt.LeftButton)) {
        root.gearGestures++;
        if (typeof root.pluginApi.openSettings === "function")
          root.pluginApi.openSettings(root);
        return;
      }
      root.lastGesture = Qt.point(mouse.x, mouse.y);
      root.gestures++;
      if (typeof root.pluginApi.showContextMenu !== "function")
        return;
      const options = root.contentOnly ? {
                                           kind: "content"
                                         } : {};
      if (root.anchorMode === "tile")
        options.anchor = tile;
      else if (root.anchorMode === "point")
        options.anchor = Qt.point(mouse.x, mouse.y);
      root.pluginApi.showContextMenu(root, () => {
        root.builds++;
        const rows = [
                {
                  id: "item-" + root.builds,
                  label: "Fixture action " + root.builds,
                  checked: root.builds % 2 === 1
                },
                {
                  id: "disabled",
                  label: "Disabled fixture action",
                  enabled: false
                },
                {
                  id: "hidden",
                  label: "Hidden fixture action",
                  visible: false
                }
              ];
        if (root.iconForms) {
          rows.push({
                      id: "key",
                      label: "Icon key",
                      icon: "calendar"
                    });
          rows.push({
                      id: "resolved",
                      label: "Icon resolved",
                      icon: Icon.calendar
                    });
          rows.push({
                      id: "image",
                      label: "Icon source",
                      icon: {
                        type: "svg",
                        source: "file://" + Quickshell.shellDir + "/Assets/noctalia.svg"
                      }
                    });
          rows.push({
                      id: "fallback",
                      label: "Icon action",
                      action: "open-calendar"
                    });
          rows.push({
                      id: "override",
                      label: "Icon override",
                      action: "open-launcher",
                      icon: Icon.calendar
                    });
          rows.push({
                      id: "null",
                      label: "Icon suppressed",
                      action: "open-calendar",
                      icon: null
                    });
          rows.push({
                      id: "reserved",
                      label: "Icon reserved",
                      reserveIconSpace: true
                    });
        }
        if (root.largeMenu) {
          for (let i = 0; i < 50; i++)
            rows.push({
                        id: i,
                        label: "Constrained row " + i + " ".padEnd(2, "-") + "wide ".repeat(100)
                      });
        }
        return rows;
      }, id => {
        root.selected = id;
        root.selections++;
        root.pluginApi.mainInstance.dispatches++;
        root.closedAtDispatch = !PanelService.popupMenuWindows[root.screen.name]?.visible;
      }, options);
    }
  }

  NButton {
    id: panelGearButton
    visible: root.site === "panel"
    anchors.top: parent.top
    anchors.right: parent.right
    icon: Icon.settings
    text: "Settings"
    property bool closeSource: false
    onClicked: root.requestPanelSettings(closeSource)
  }
}
