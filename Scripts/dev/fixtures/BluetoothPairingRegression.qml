import QtQuick
import Quickshell
import qs.Services.Networking

ShellRoot {
  id: root
  property int submitted: 0

  function enterPin(): void {
    if (!BluetoothService.pinRequired)
      return;
    const codes = ["0123", "456789"];
    if (submitted >= codes.length)
      throw new Error("Unexpected additional PIN prompt");
    BluetoothService.submitPin(codes[submitted++]);
  }

  Connections {
    target: BluetoothService
    function onPinRequiredChanged() {
      if (BluetoothService.pinRequired)
        Qt.callLater(root.enterPin);
    }
    function on_PairingSuspendedChanged() {
      if (!BluetoothService._pairingSuspended && root.submitted === 2) {
        console.info("BLUEZ_QML: PASS");
        Qt.quit();
      }
    }
  }

  Component.onCompleted: {
    BluetoothService.pairWithBluetoothctl({
                                            address: "00:11:22:33:44:55"
                                          });
  }
}
