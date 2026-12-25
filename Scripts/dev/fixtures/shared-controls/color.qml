import QtQuick
import QtQuick.Window
import Quickshell
import "Helpers/ColorList.js" as ColorList
import qs.Commons
import qs.Widgets

ShellRoot {
  id: root
  property var applied: []

  Window {
    width: 1000
    height: 1000
    visible: true

    NColorPickerDialog {
      id: picker
      onColorSelected: color => root.applied = root.applied.concat(color.toString())
    }

    SharedControlSteps {
      id: steps
      anchors.fill: parent
      readonly property Item field: one(picker.contentItem, item => typeof item.updateColor === "function")
      readonly property var swatches: all(picker.contentItem, item => item.modelData?.name !== undefined && item.modelData.color !== undefined && item.border !== undefined)
      readonly property var paletteSwatches: swatches.slice(-ColorList.colors.length)

      function near(value, wanted) {
        return Math.abs(value - wanted) < 0.02;
      }
      function pick(mode, x, y) {
        picker.editMode = mode;
        picker.selectedColor = Qt.hsva(0.6, 0.5, 0.8, 1);
        click(field, field.width * x, field.height * (1 - y));
      }
      function marked() {
        return paletteSwatches.filter(swatch => swatch.border.width === 2).map(swatch => swatch.color.toString());
      }
      // Swatches that are not marked although their own color is selected.
      function unmarked() {
        return paletteSwatches.filter(swatch => {
          picker.selectedColor = swatch.color;
          return swatch.border.width !== 2;
        }).map(swatch => swatch.modelData.name);
      }

      Component.onCompleted: run([
                                   {
                                     name: "the picker opens",
                                     act: () => picker.open(),
                                     until: () => picker.opened && field.width > 100 && paletteSwatches.length > 0
                                   },
                                   same("every palette color is marked when it is selected", unmarked, []),
                                   {
                                     name: "only the selected color is marked",
                                     act: () => picker.selectedColor = "#E91E63",
                                     until: () => marked().length > 0 && marked().every(color => color === "#e91e63")
                                   },
                                   {
                                     name: "the same color with another alpha is not marked",
                                     act: () => picker.selectedColor = "#80e91e63",
                                     until: () => marked().length === 0
                                   },
                                   {
                                     name: "picking in S mode keeps the picked hue",
                                     act: () => pick(NColorPickerDialog.EditMode.S, 0.25, 0.75),
                                     until: () => near(picker.selectedColor.hsvHue, 0.25) && near(picker.selectedColor.hsvValue, 0.75) && near(picker.stableHue, 0.25)
                                   },
                                   {
                                     name: "the hue survives black",
                                     act: () => {
                                       pick(NColorPickerDialog.EditMode.S, 0.25, 0.75);
                                       picker.selectedColor = "#000000";
                                       picker.editMode = NColorPickerDialog.EditMode.H;
                                     },
                                     until: () => picker.selectedColor.hsvValue === 0 && near(picker.displayHue, 0.25)
                                   },
                                   {
                                     name: "H mode then picks a color of that hue",
                                     act: () => click(field, field.width * 0.9, field.height * 0.1),
                                     until: () => near(picker.selectedColor.hsvHue, 0.25) && near(picker.selectedColor.hsvValue, 0.9)
                                   },
                                   {
                                     name: "picking in V mode keeps the picked hue",
                                     act: () => pick(NColorPickerDialog.EditMode.V, 0.3, 0.7),
                                     until: () => near(picker.selectedColor.hsvHue, 0.3) && near(picker.selectedColor.hsvSaturation, 0.7) && near(picker.stableHue, 0.3)
                                   },
                                   same("nothing was applied while picking", () => root.applied, []),
                                   {
                                     name: "Apply sends the selected color",
                                     act: () => {
                                       picker.selectedColor = "#336699";
                                       click(all(picker.contentItem, item => item.text === I18n.tr("common.apply") && item.outlined !== undefined).pop());
                                     },
                                     until: () => root.applied.join() === "#336699" && !picker.visible
                                   }
                                 ])
    }
  }
}
