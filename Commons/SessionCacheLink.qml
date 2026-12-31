import QtQuick
import Quickshell
import "../Helpers/OwnedProcess.js" as OwnedProcess

// Set up the pipeline cache before anything can construct a window.
QtObject {
  id: root
  property bool ready: false

  Component.onCompleted: OwnedProcess.runStatus(root, ["bash", Quickshell.shellPath("Scripts/bash/session-cache-link.sh")], function (result) {
    if (!result.success)
      console.warn("The session pipeline cache could not be prepared.");
    root.ready = true;
  })
}
