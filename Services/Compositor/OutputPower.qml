import QtQuick
import "../../Helpers/OutputPower.js" as Power
import "../../Helpers/OwnedProcess.js" as OwnedProcess
import qs.Commons

// Screen power for compositors without a command of their own. wlopm only
// changes the power mode, so outputs keep their layout and mode; disabling
// them instead could leave no screen at all.
QtObject {
  id: root

  required property string owner

  readonly property var _requests: Power.create((on, done) => OwnedProcess.run(root, Power.command(on), null, done), message => Logger.w(root.owner, message))

  function setPower(on) {
    _requests.request(on);
  }
}
