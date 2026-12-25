import QtQuick
import Quickshell
import qs.Commons
import qs.Modules.Toast as Toasts
import qs.Services.Networking
import qs.Services.UI

ShellRoot {
  id: root
  property var warnings: []

  // What the renderer was given, after its own defaults.
  function rendered(warning) {
    toast.show(warning.title, warning.description, warning.icon, warning.type, warning.duration, warning.label, warning.callback);
    return [toast.type, toast.icon, toast.duration, toast.actionLabel, toast.description !== ""];
  }

  function expect(index, expected, name) {
    const actual = rendered(warnings[index]);
    probe.check(JSON.stringify(actual) === JSON.stringify(expected), `${name}: ${JSON.stringify(actual)}`);
  }

  Connections {
    target: ToastService
    function onNotify(title, description, icon, type, duration, actionLabel, actionCallback) {
      if (type === "warning")
        root.warnings = root.warnings.concat([
                                               {
                                                 title: title,
                                                 description: description,
                                                 icon: icon,
                                                 type: type,
                                                 duration: duration,
                                                 label: actionLabel,
                                                 callback: actionCallback
                                               }
                                             ]);
    }
  }

  FloatingWindow {
    visible: true
    implicitWidth: 800
    implicitHeight: 400
    Toasts.Toast {
      id: toast
    }
  }

  NotificationProbe {
    id: probe
    useProducer: false
    steps: [["settings", () => Settings.isLoaded && I18n.isLoaded, () => {
      NetworkService._connectOperation = "fixture";
      NetworkService._onConnectFinished({
                                          id: "fixture",
                                          ok: false,
                                          status: "failed",
                                          error: "not found"
                                        }, "network");
    }], ["a failed connection", () => root.warnings.length === 1, () => {
      root.expect(0, ["warning", "", 4000, "", true], "failed Wi-Fi connection");
      Settings.data.general.lockScreenPlugin = "abc123:not-installed";
      LockScreenRegistry._healSelection();
    }], ["a missing lock screen", () => root.warnings.length === 2, () => {
      root.expect(1, ["warning", "", 5000, "", true], "missing lock screen plugin");
      // Nobody owns this name, so the bus rejects the real call.
      NmState._owner = "org.atmosphera.Fixture.Absent";
      NmState.degraded = false;
      NetworkService.setWifiEnabled(true);
    }], ["a rejected Wi-Fi switch", () => root.warnings.length === 3, () => {
      root.expect(2, ["warning", "", 4000, "", true], "rejected Wi-Fi switch");
      let calls = 0;
      ToastService.showWarning("positional", "text", 8000, "Mute", () => calls++);
      root.expect(3, ["warning", "", 8000, "Mute", true], "positional warning with an action");
      root.warnings[3].callback();
      probe.check(calls === 1, "the action keeps its callback");
      ToastService.showWarning("positional");
      root.expect(4, ["warning", "", 4000, "", false], "positional defaults");
      if (ToastService.showWarningRequest) {
        ToastService.showWarningRequest({
                                          title: "named",
                                          durationMs: 1234,
                                          action: {
                                            label: "Go",
                                            onTriggered: () => calls++
                                          }
                                        });
        root.expect(5, ["warning", "", 1234, "Go", false], "named warning");
        root.warnings[5].callback();
        probe.check(calls === 2, "the named action keeps its callback");
      }
    }]]
  }
}
