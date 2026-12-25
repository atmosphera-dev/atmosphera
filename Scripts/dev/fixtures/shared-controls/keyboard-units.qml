import QtQuick
import QtQuick.Window
import Quickshell
import "Helpers/ActivationKey.js" as ActivationKey
import qs.Commons

ShellRoot {
  Window {
    width: 100
    height: 100
    visible: true
    SharedControlSteps {
      id: steps
      function press(key, repeat) {
        const event = {
          key: key,
          isAutoRepeat: repeat,
          accepted: false
        };
        return [ActivationKey.isActivation(event), event.accepted];
      }
      Component.onCompleted: run([same("each activation key fires once", () => [Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter].map(key => press(key, false)), [[true, true], [true, true], [true, true]]), same("a held key is consumed without firing", () => press(Qt.Key_Space, true), [false, true]), same("other keys pass through", () => press(Qt.Key_Tab, false),
      [false, false])])
    }
  }
}
