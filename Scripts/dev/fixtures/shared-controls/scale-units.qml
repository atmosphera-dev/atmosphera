import QtQuick
import QtQuick.Window
import Quickshell
import "Helpers/StyleMath.js" as StyleMath
import qs.Commons

ShellRoot {
  Window {
    width: 100
    height: 100
    visible: true
    SharedControlSteps {
      Component.onCompleted: run([same("default, fixed and other families", () => ["Sans", "Mono", "Other"].map(family => StyleMath.fontScaleForFamily(family, "Sans", 1.25, 1.5)), [1.25, 1.5, 1.5]), same("the default wins when both settings name one family", () => StyleMath.fontScaleForFamily("Sans", "Sans", 1.25, 1.5), 1.25)])
    }
  }
}
