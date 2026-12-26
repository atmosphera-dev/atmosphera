// Input-method secure-mode probe (M22, cases 9 and 9b). Runs as the qs entry of a
// disposable shell copy made by inputmethod-regression.py, with the shell itself
// stopped, so this process is the only InputMethodService client besides fcitx5.
//
// The harness decides what happens when, through the secureMode IPC target. Each
// row is one INPUT_METHOD_SECURE|<json> console line, printed when it became true:
//   ready     the service has started and looked for fcitx5
//   attached  the service found fcitx5
//   entered   fcitx5 is deactivated and the service keeps what it will restore
//   exited    the restore after exit() has ended
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Services.Keyboard

Item {
  id: root

  readonly property bool attached: InputMethodService.fcitx5Available
  readonly property var held: InputMethodService._secureSnapshot
  readonly property bool entered: held !== null && InputMethodService.secureModeActive && !InputMethodService.active
  property bool leaving: false
  readonly property bool exited: leaving && held === null && !InputMethodService._opBusy

  onAttachedChanged: {
    if (attached)
      publish("attached");
  }
  onEnteredChanged: {
    if (entered)
      publish("entered");
  }
  onExitedChanged: {
    if (exited)
      publish("exited");
  }

  function publish(phase) {
    console.log("INPUT_METHOD_SECURE|" + JSON.stringify({
                                                          "phase": phase,
                                                          "fcitx5Available": InputMethodService.fcitx5Available,
                                                          "secureModeActive": InputMethodService.secureModeActive,
                                                          "active": InputMethodService.active,
                                                          "group": InputMethodService.currentGroup,
                                                          "im": InputMethodService.currentIM,
                                                          "held": root.held
                                                        }));
  }

  // The session's start does this for the shell; nothing else finds a running fcitx5.
  Component.onCompleted: {
    InputMethodService.init();
    publish("ready");
  }

  // Only for a harness that is gone; its waits are shorter.
  Timer {
    interval: 300000
    running: true
    onTriggered: Qt.exit(2)
  }

  IpcHandler {
    target: "secureMode"
    function enter(): void {
      InputMethodService.enterSecureMode();
    }
    function exit(): void {
      InputMethodService.exitSecureMode();
      root.leaving = true;
    }
  }
}
