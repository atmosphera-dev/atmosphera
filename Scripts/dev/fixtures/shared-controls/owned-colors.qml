import QtQuick
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Widgets

// The color controls show what their owner gives them, also after a choice,
// whether the owner accepted it or refused it.
ShellRoot {
  id: root
  property bool accepts: true
  property var chosen: []
  property string colorKey: "none"
  property color picked: "#112233"

  Window {
    id: window
    width: 1000
    height: 1000
    visible: true

    Column {
      width: 800
      spacing: 20
      NColorChoice {
        id: choice
        width: 800
        currentKey: root.colorKey
        requestKey: key => {
          root.chosen = root.chosen.concat(key);
          if (root.accepts)
            root.colorKey = key;
        }
      }
      NColorPicker {
        id: picker
        width: 300
        selectedColor: root.picked
        requestColor: color => {
          root.chosen = root.chosen.concat(color.toString());
          if (root.accepts)
            root.picked = color;
        }
      }
    }

    SharedControlSteps {
      id: steps
      anchors.fill: parent
      z: -1

      function said(text) {
        return root.chosen.join() === text;
      }
      function edit(name, accepts, act, until) {
        return {
          name: name,
          act: () => {
            root.chosen = [];
            root.accepts = accepts;
            act();
          },
          settle: 2,
          until: until
        };
      }
      function circle(key) {
        return one(choice, item => item.isSelected !== undefined && item.modelData.key === key);
      }
      function selectedKeys() {
        return all(choice, item => item.isSelected === true).map(item => item.modelData.key).join();
      }
      function pickerOpen() {
        return all(window.contentItem, item => typeof item.updateColor === "function").length === 1;
      }
      function pickColor(color) {
        const field = one(window.contentItem, item => item.inputItem !== undefined && /^#/.test(item.text));
        field.text = color;
        field.editingFinished();
        click(one(window.contentItem, item => item.text === I18n.tr("common.apply") && item.outlined !== undefined));
      }

      Component.onCompleted: run([edit("a refused color choice stays unselected", false, () => click(circle("primary")), () => said("primary") && selectedKeys() === "none"), edit("an accepted one is selected", true, () => click(circle("primary")), () => said("primary") && selectedKeys() === "primary"), edit("a later choice of the owner shows too", true, ()
                                                                                                                                                                                                                                                                                                                     => root.colorKey = "error", () => said("")
                                                                                                                                                                                                                                                                                                                                                       && selectedKeys(
                                                                                                                                                                                                                                                                                                                                                         ) === "error"),
                                  edit("the picker opens", false, () => click(picker), pickerOpen), edit("a refused picked color isn't shown", false, () => pickColor("#445566"), () => said("#445566") && picker.selectedColor.toString() === "#112233"), edit("the picker opens again", true, () => click(picker), pickerOpen), edit("an accepted one is shown", true,
                                                                                                                                                                                                                                                                                                                                       () => pickColor("#445566"), ()
                                                                                                                                                                                                                                                                                                                                       => said("#445566")
                                                                                                                                                                                                                                                                                                                                          && picker.selectedColor.toString(
                                                                                                                                                                                                                                                                                                                                            ) === "#445566"), edit(
                                    "a later color of the owner shows too", true, () => root.picked = "#778899", () => picker.selectedColor.toString() === "#778899")])
    }
  }
}
