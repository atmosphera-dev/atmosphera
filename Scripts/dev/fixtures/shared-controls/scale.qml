import QtQuick
import QtQuick.Window
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Services.UI
import qs.Widgets

ShellRoot {
  id: root

  // No plugin service runs here, and the buttons draw their icons from this set.
  FileView {
    path: Quickshell.shellDir + "/builtin/plugins/atmosphera-icons/icons.json"
    onLoaded: {
      IconRegistry.register("dev:atmosphera-icons", JSON.parse(text()), Quickshell.shellDir + "/builtin/plugins/atmosphera-icons");
      steps.start();
    }
  }

  component Buttons: Row {
    id: row
    property bool scaled: true
    AtmoIconButton {
      icon: Icon.close
      applyUiScale: row.scaled
    }
    // The click area grows with the bar; the drawn button and its icon do not.
    AtmoIconButton {
      width: 200
      height: 200
      icon: Icon.close
      applyUiScale: row.scaled
    }
    AtmoIconButtonHot {
      icon: Icon.close
      applyUiScale: row.scaled
    }
  }

  Window {
    width: 1000
    height: 600
    visible: true
    Column {
      NText {
        id: plain
        text: "plain"
        pointSize: 10
      }
      // As the System Stats panel writes its values.
      NText {
        id: fixed
        text: "42%"
        font.family: Settings.data.ui.fontFixed
        pointSize: 10
      }
      NText {
        id: unscaled
        text: "42%"
        family: Settings.data.ui.fontFixed
        applyUiScale: false
        pointSize: 10
      }
      NText {
        id: explicitSize
        text: "42%"
        font.family: Settings.data.ui.fontFixed
        font.pointSize: 13
      }
      Buttons {
        id: buttons
      }
      Buttons {
        id: plainButtons
        scaled: false
      }
    }
    SharedControlSteps {
      id: steps
      property var fullSize: []

      function sizes() {
        return [plain, fixed, unscaled, explicitSize].map(label => Math.round(label.font.pointSize * 100) / 100);
      }
      function setScales(ui, defaultFont, fixedFont) {
        Settings.data.general.scaleRatio = ui;
        Settings.data.ui.fontDefaultScale = defaultFont;
        Settings.data.ui.fontFixedScale = fixedFont;
      }
      // The icon's point size against the width of the square it is drawn in.
      function proportions(row) {
        return all(row, item => item.baseSize !== undefined).map(proportion);
      }
      function proportion(button) {
        const icon = one(button, item => item._resolved !== undefined);
        return icon.font.pointSize / (button.buttonSize ?? button.width);
      }
      function sizesWith(name, scales, expected) {
        return {
          name: name,
          act: () => setScales(...scales),
          until: () => JSON.stringify(sizes()) === JSON.stringify(expected)
        };
      }
      // Odd-pixel rounding moves the ratio a little; a second scale moves it by the scale.
      function proportionsKept(name, scale) {
        return {
          name: name,
          act: () => setScales(scale, 1, 1),
          settle: 2,
          until: () => proportions(buttons).concat(proportions(plainButtons)).every((value, i) => Math.abs(value / fullSize[i] - 1) < 0.08)
        };
      }

      function start() {
        Settings.data.ui.fontDefault = "Noto Sans";
        Settings.data.ui.fontFixed = "Noto Sans Mono";
        run(cases());
      }

      function cases() {
        return [sizesWith("everything at 100%", [1, 1, 1], [10, 10, 10, 13]),
                {
                  name: "icon proportions at 100%",
                  act: () => fullSize = proportions(buttons).concat(proportions(plainButtons)),
                  until: () => fullSize.length === 6 && fullSize.every(value => value > 0.3)
                },
                sizesWith("a fixed-font label follows the fixed-font scale", [1, 1, 1.5], [10, 15, 15, 13]), sizesWith("and not the default-font scale", [1, 1.5, 1], [15, 10, 10, 13]), sizesWith("the UI scale multiplies once", [1.5, 1, 1.2], [15, 18, 12, 13]),
                {
                  name: "a family set later changes the scale",
                  act: () => {
                    setScales(1, 1, 1.5);
                    plain.font.family = Settings.data.ui.fontFixed;
                  },
                  until: () => plain.font.pointSize === 15
                },
                {
                  name: "an unset default font still uses the default scale",
                  act: () => {
                    setScales(1, 1.25, 1.5);
                    Settings.data.ui.fontDefault = "";
                    plain.font.family = Qt.binding(() => plain.family);
                  },
                  until: () => plain.font.pointSize === 12.5
                },
                proportionsKept("icons keep their proportion at 80%", 0.8), proportionsKept("icons keep their proportion at 120%", 1.2), proportionsKept("icons keep their proportion at 150%", 1.5)];
      }
    }
  }
}
