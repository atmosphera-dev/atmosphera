import QtQuick
import QtQuick.Window
import Quickshell
import qs.Commons
import qs.Modules.Panels.Settings.Tabs.General
import qs.Services.UI

ShellRoot {
  id: root
  property var ended: []
  property var takeover: null

  function begin(name, onEnd) {
    return PanelService.beginKeyRecording(() => {
      root.ended = root.ended.concat(name);
      if (onEnd)
        onEnd();
    });
  }

  Window {
    width: 700
    height: 700
    visible: true
    KeybindsSubTab {
      id: page
      width: 600
    }
    SharedControlSteps {
      id: steps
      function ownership() {
        root.ended = [];
        const a = root.begin("a"), b = root.begin("b");
        PanelService.endKeyRecording(a);
        const held = PanelService.isKeybindRecording;
        PanelService.endKeyRecording(b);
        return [root.ended, held, PanelService.isKeybindRecording];
      }
      function reentrant() {
        root.ended = [];
        root.begin("a", () => root.takeover = root.begin("c"));
        const b = root.begin("b");
        const state = [root.ended, PanelService.isKeyRecordingCurrent(b), PanelService.isKeyRecordingCurrent(root.takeover)];
        PanelService.endKeyRecording(b);
        state.push(PanelService.isKeybindRecording);
        PanelService.endKeyRecording(root.takeover);
        return state;
      }
      // Every pair in both directions: a key bound to one action is refused for another.
      function acceptedPairs() {
        const actions = Object.keys(Keybinds.navigationActions());
        const accepted = [];
        for (const owner of actions)
          for (const edited of actions) {
            const taken = Keybinds.getKeybindConflict("ctrl+x", "general.keybinds." + edited, {
                                                        general: {
                                                          keybinds: {
                                                            [owner]: ["Ctrl+X"]
                                                          }
                                                        }
                                                      });
            if ((owner === edited) !== (taken === null))
              accepted.push(owner + "/" + edited);
          }
        return accepted;
      }
      Component.onCompleted: run([same("a stale release leaves the new recording in place", ownership, [["a"], true, false]), same("a recording started while another ends wins", reentrant, [["a", "b"], false, true, true]), same("the no-owner release is harmless", () => [PanelService.isKeyRecordingCurrent(null), PanelService.endKeyRecording(null)
      === undefined], [false, true]), same("a key taken by any action is refused for every other", acceptedPairs, []), same("the conflict check covers every action on the settings page", () => all(page, item => item.settingsPath !== undefined && item.currentKeybinds !== undefined).map(item => item.settingsPath.split(".").pop()).sort(), Object.keys(
        Keybinds.navigationActions()).sort())])
    }
  }
}
