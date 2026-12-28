import QtQuick
import Quickshell
import Quickshell.Io
import qs.Modules.FileChooser

// Two pickers in windows of their own, then one with every view, each while the
// decoder still works on their picture. decoder-steps.py holds and watches it.
ShellRoot {
  id: root
  readonly property var pictures: JSON.parse(Quickshell.env("IMAGE_PICTURES"))
  property string picture: "shared"
  property int step: 0
  property bool firstOpen: true
  property bool secondOpen: true
  property bool chooserOpen: false
  property var result: ({})
  readonly property var pickers: [first.thumbnailState.state, second.thumbnailState.state]
  readonly property var views: Array.from({
                                            length: entries.count
                                          }, (_, index) => entries.itemAt(index)?.thumbnailState.state)

  component Entry: FileEntry {
    name: root.picture + ".png"
    path: root.pictures[root.picture]
    directory: false
    bytes: 100
    modified: 1792260000000
    iconSize: 96
    columnWidths: [180, 80, 150]
    width: 200
    height: 170
  }
  FloatingWindow {
    implicitWidth: 220
    implicitHeight: 180
    Entry {
      id: first
      thumbnailActive: root.firstOpen
    }
  }
  FloatingWindow {
    implicitWidth: 220
    implicitHeight: 180
    Entry {
      id: second
      thumbnailActive: root.secondOpen
    }
  }
  FloatingWindow {
    implicitWidth: 600
    implicitHeight: 540
    Repeater {
      id: entries
      model: ["grid", "compact", "list"]
      Entry {
        required property string modelData
        required property int index
        y: index * 180
        width: 570
        compactMode: modelData === "compact"
        listMode: modelData === "list"
        thumbnailActive: root.chooserOpen
      }
    }
  }

  function ask(request) {
    steps.write(request + " " + picture + "\n");
  }
  function answered(value) {
    if (step === 0) {
      result.sharedWhileHeld = pickers;
      step = 1;
      ask("release");
    } else if (step === 2) {
      firstOpen = false;
      step = 3;
    } else if (step === 4) {
      result.workerAfterFirst = value;
      result.secondAfterFirst = second.thumbnailState.state;
      secondOpen = false;
      step = 5;
    } else if (step === 6) {
      result.cancelledByLast = value;
      picture = "closing";
      chooserOpen = true;
      step = 7;
      ask("held");
    } else if (step === 7) {
      result.viewsWhileHeld = views;
      chooserOpen = false;
      step = 8;
    } else if (step === 9) {
      result.cancelledByClose = value;
      console.log("IMAGE_BASELINE|" + JSON.stringify(result));
      Qt.quit();
    }
  }
  // What the pickers show moves the steps on; the rest waits for the decoder.
  function shown() {
    if (step === 1 && pickers.every(state => state === "ready")) {
      result.sharedReady = true;
      step = 2;
      first.grabToImage(image => {
        console.log("IMAGE_GRAB|" + JSON.stringify({
                                                     name: "shared-picture",
                                                     saved: image.saveToFile(Quickshell.env("IMAGE_OUTPUT") + "/shared-picture.png")
                                                   }));
        picture = "joint";
        ask("held");
      });
    } else if (step === 3 && pickers[0] === "idle") {
      step = 4;
      ask("works");
    } else if (step === 5 && pickers[1] === "idle") {
      step = 6;
      ask("cancelled");
    } else if (step === 8 && views.every(state => state === "idle")) {
      step = 9;
      ask("cancelled");
    }
  }
  Process {
    id: steps
    stdinEnabled: true
    running: true
    command: ["python3", "-B", Quickshell.env("IMAGE_DECODER_STEPS")]
    stdout: SplitParser {
      onRead: line => root.answered(JSON.parse(line))
    }
    onStarted: root.ask("held")
    onExited: Qt.exit(4)
  }
  Timer {
    interval: 50
    running: true
    repeat: true
    onTriggered: root.shown()
  }
  Timer {
    interval: 22000
    running: true
    onTriggered: Qt.exit(3)
  }
}
