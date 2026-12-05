import QtQuick
import Quickshell
import "../../../Services/Plugins/PluginShellRequests.js" as Requests

ShellRoot {
  id: root

  property int failures: 0
  property bool current: true
  property bool staging: false
  property var issued: []
  property var events: []

  function same(label, observed, expected): void {
    const passed = JSON.stringify(observed) === JSON.stringify(expected);
    if (!passed)
      ++failures;
    console.log("PROFILE_THEME_RELOAD_UNIT|" + JSON.stringify({
                                                                label,
                                                                observed,
                                                                expected,
                                                                passed
                                                              }));
  }

  function isCurrent(): bool {
    return current;
  }

  function canAdmit(): bool {
    return current && !staging;
  }

  function queue(settle): void {
    issued.push(settle);
  }

  function record(receipt): void {
    events.push(receipt);
  }

  function checkRefusals(): void {
    same("no Main", Requests.requestProfileThemeReload(null, canAdmit, queue, record, isCurrent), false);
    same("no native route", Requests.requestProfileThemeReload("Main.qml", canAdmit, null, record, isCurrent), false);
    same("invalid callback", Requests.requestProfileThemeReload("Main.qml", canAdmit, queue, "not callable", isCurrent), false);
    current = false;
    same("retired at admission", Requests.requestProfileThemeReload("Main.qml", canAdmit, queue, record, isCurrent), false);
    same("refusal neither queues nor delivers", [issued.length, events.length], [0, 0]);
    current = true;
  }

  function checkDelivery(): void {
    const success = {
      status: "reloaded",
      error: {
        code: ""
      }
    };
    const failure = {
      status: "failed",
      error: {
        code: "colors-load"
      }
    };
    same("admission", Requests.requestProfileThemeReload("Main.qml", canAdmit, queue, record, isCurrent), true);
    same("admission is not completion", [issued.length, events.length], [1, 0]);
    issued[0](success);
    issued[0](failure);
    same("first completion only", events, [success]);
    same("second request admitted", Requests.requestProfileThemeReload("Main.qml", canAdmit, queue, record, isCurrent), true);
    issued[1](failure);
    same("native failure receipt unchanged", events, [success, failure]);
    same("third request admitted", Requests.requestProfileThemeReload("Main.qml", canAdmit, queue, record, isCurrent), true);
    current = false;
    issued[2](success);
    current = true;
    issued[2](success);
    same("stale completion stays inert", events, [success, failure]);
    same("admitted before staging", Requests.requestProfileThemeReload("Main.qml", canAdmit, queue, record, isCurrent), true);
    staging = true;
    same("new request refused while staging", Requests.requestProfileThemeReload("Main.qml", canAdmit, queue, record, isCurrent), false);
    issued[3](success);
    same("staging preserves the current revision receipt", events, [success, failure, success]);
    staging = false;
    issued[3](failure);
    same("settled receipt not repeated after staging", events, [success, failure, success]);
  }

  function run(): void {
    same("reload policy available", typeof Requests.requestProfileThemeReload, "function");
    if (failures === 0) {
      checkRefusals();
      checkDelivery();
    }
    console.log("PROFILE_THEME_RELOAD_UNITS_DONE|" + failures);
    Qt.exit(failures === 0 ? 0 : 1);
  }

  Component.onCompleted: Qt.callLater(root.run)
}
