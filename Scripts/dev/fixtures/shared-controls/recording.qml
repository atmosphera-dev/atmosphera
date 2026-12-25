import QtQuick
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Services.UI
import qs.Widgets

ShellRoot {
  id: root
  property var recorded: []
  property int escapes: 0

  Window {
    width: 900
    height: 600
    visible: true

    Shortcut {
      sequence: "Escape"
      enabled: !PanelService.isKeybindRecording
      onActivated: root.escapes++
    }

    Column {
      width: 800
      spacing: 20
      Loader {
        id: first
        width: 800
        sourceComponent: NKeybindRecorder {
          width: 800
          label: "first"
          maxKeybinds: 1
          settingsPath: "general.keybinds.keyDown"
        }
      }
      NKeybindRecorder {
        id: second
        width: 800
        label: "second"
        maxKeybinds: 1
        settingsPath: "general.keybinds.keyUp"
        onKeybindsChanged: keys => root.recorded = root.recorded.concat(keys)
      }
      Item {
        id: elsewhere
        width: 10
        height: 10
      }
    }

    SharedControlSteps {
      id: steps
      // Behind the controls, which the pointer events have to reach.
      z: -1
      anchors.fill: parent

      function startOn(recorder) {
        click(recorder, recorder.width - 120);
      }
      function recording(recorder) {
        return PanelService.isKeybindRecording && recorder.recordingIndex === 0;
      }
      function free() {
        return !PanelService.isKeybindRecording;
      }
      function start(name, recorder) {
        return {
          name: name,
          act: () => startOn(recorder()),
          until: () => recording(recorder())
        };
      }

      Component.onCompleted: run([start("a click starts recording", () => first.item),
                                  {
                                    name: "hiding the recorder gives shortcuts back",
                                    act: () => first.visible = false,
                                    until: () => free()
                                  },
                                  {
                                    name: "Escape works again",
                                    act: () => key(Qt.Key_Escape),
                                    until: () => root.escapes === 1
                                  },
                                  {
                                    name: "a recorder shown again starts idle",
                                    act: () => first.visible = true,
                                    until: () => first.item.recordingIndex === -1
                                  },
                                  start("recording starts again", () => first.item),
                                  {
                                    name: "destroying the recorder gives shortcuts back",
                                    act: () => first.active = false,
                                    until: () => free()
                                  },
                                  {
                                    name: "the recorder returns",
                                    act: () => first.active = true,
                                    until: () => first.item && free()
                                  },
                                  start("the first recorder takes the keyboard", () => first.item), start("the second recorder takes over", () => second), same("the first one stopped", () => first.item.recordingIndex, -1),
                                  {
                                    name: "destroying the first leaves the second recording",
                                    act: () => first.active = false,
                                    settle: 3,
                                    until: () => recording(second)
                                  },
                                  {
                                    name: "the chord goes to the second",
                                    act: () => key(Qt.Key_K, Qt.ControlModifier | Qt.AltModifier),
                                    until: () => root.recorded.join() === "Ctrl+Alt+K" && free()
                                  },
                                  start("recording once more", () => second),
                                  {
                                    name: "moving focus elsewhere ends it",
                                    act: () => elsewhere.forceActiveFocus(),
                                    until: () => free() && second.recordingIndex === -1
                                  },
                                  start("recording a taken key", () => second),
                                  {
                                    name: "the Remove key is refused for another action",
                                    act: () => key(Qt.Key_Delete, Qt.ShiftModifier),
                                    until: () => second.hasConflict && root.recorded.length === 1
                                  },
                                  {
                                    name: "hiding during the refusal gives shortcuts back",
                                    act: () => second.visible = false,
                                    until: () => free() && !second.hasConflict
                                  },
                                  {
                                    name: "a new recording outlives the old refusal's timer",
                                    act: () => {
                                      second.visible = true;
                                      Qt.callLater(() => startOn(second));
                                    },
                                    settle: 50,
                                    until: () => recording(second) && !second.hasConflict
                                  }
                                 ])
    }
  }
}
