import AtmospheraSettingsTest 1.0
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons

ShellRoot {
  SettingsBootstrap {
    id: bootstrap
  }
  Loader {
    active: bootstrap.ready
    sourceComponent: Component {
      Item {
        id: root
        property bool started: false
        property bool finished: false
        property string answered: ""
        NativeStoreProbe {
          id: observation
          target: Settings.store
        }
        function check(ok, message) {
          if (!ok)
            throw new Error("NATIVE_IO_ASSERT: " + message);
        }
        function begin() {
          if (started || !Settings.isLoaded)
            return;
          started = true;
          if (Quickshell.env("NATIVE_IO_COLD") === "1") {
            check(Settings.data.ui.fontDefaultScale === 1.25, "cold actual consumer");
            console.log("NATIVE_IO: COLD_PASS");
            Qt.exit(0);
            return;
          }
          Settings.data.ui.fontDefaultScale = 1.25;
          Settings.saveSelected([["ui", "fontDefaultScale"]], function (result) {
            finished = true;
            check(result.status === "saved", "actual readback receipt");
            check(Settings.data.ui.fontDefaultScale === 1.25, "actual consumer after publication");
            const state = observation.sample([["ui", "fontDefaultScale"]]);
            check(state.paths["ui.fontDefaultScale"].latestInput !== "0" && state.inputs.length > 0, "actual native owner observed");
            check(answered !== "", "GUI answered while the native worker was held");
            console.log("NATIVE_IO: SAVED_PASS");
            Qt.exit(0);
          });
        }
        Component.onCompleted: begin()
        Connections {
          target: Settings
          function onSettingsLoaded() {
            root.begin();
          }
        }
        // The driver asks once it has seen the write held on disk, so the
        // answer comes from a GUI thread that runs during that hold.
        IpcHandler {
          target: "nativeIo"
          function observeHeld(request: string): string {
            const answer = {
              request: request,
              pending: root.started && !root.finished,
              value: Settings.data.ui.fontDefaultScale
            };
            if (answer.pending && answer.value === 1.25)
              root.answered = request;
            return JSON.stringify(answer);
          }
        }
        Timer {
          interval: 20000
          running: true
          onTriggered: {
            console.error("NATIVE_IO_ASSERT: deadline");
            Qt.exit(2);
          }
        }
      }
    }
  }
}
