import QtQuick
import QtQuick.Window
import Quickshell
import "Helpers/ColorPickerState.js" as ColorPickerState
import qs.Commons
import qs.Widgets

ShellRoot {
  Window {
    width: 100
    height: 100
    visible: true
    SharedControlSteps {
      readonly property color sample: Qt.rgba(0.2, 0.4, 0.8, 1)
      readonly property color named: "red"
      readonly property color hex: "#FF0000"
      readonly property color hsv: Qt.hsva(0, 1, 1, 1)
      readonly property color faint: "#80ff0000"
      function edit(mode) {
        const result = ColorPickerState.fieldEdit(mode, sample, 0.6, 0.25, 0.75);
        return [result.space, result.channels.map(value => Math.round(value * 100) / 100), result.hue];
      }
      Component.onCompleted: run([same("R, G and B keep the edited channel", () => [NColorPickerDialog.EditMode.R, NColorPickerDialog.EditMode.G, NColorPickerDialog.EditMode.B].map(edit), [["rgb", [0.2, 0.25, 0.75], null], ["rgb", [0.25, 0.4, 0.75], null], ["rgb", [0.25, 0.75, 0.8], null]]), same("H keeps the shown hue, S and V keep the picked one", ()
                                                                                                                                                                                                                                                                                                          => [NColorPickerDialog.EditMode.H,
                                                                                                                                                                                                                                                                                                          NColorPickerDialog.EditMode.S,
                                                                                                                                                                                                                                                                                                          NColorPickerDialog.EditMode.V].map(edit), [["hsv", [0.6, 0.25,
                                                                                                                                                                                                                                                                                                                                                              0.75], 0.6],
                                                                                                                                                                                                                                                                                                                                                     ["hsv", [0.25, 0.75,
                                                                                                                                                                                                                                                                                                                                                              0.75], 0.25],
                                                                                                                                                                                                                                                                                                                                                     ["hsv", [0.25, 0.75,
                                                                                                                                                                                                                                                                                                                                                              0.8], 0.25]]),
                                  same("an unknown mode picks nothing", () => ColorPickerState.fieldEdit(9, sample, 0, 0, 0), null), same("one color written three ways is the same", () => [ColorPickerState.sameColor(named, hex), ColorPickerState.sameColor(named, hsv)], [true, true]), same("another alpha or color is not", () => [ColorPickerState.sameColor(
                                                                                                                                                                                                                                                                                                                                           named, faint),
                                  ColorPickerState.sameColor(named, sample)], [false, false])])
    }
  }
}
