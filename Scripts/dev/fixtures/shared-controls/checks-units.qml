import QtQuick
import QtQuick.Window
import Quickshell
import "Helpers/MediaMiniVisibility.js" as MediaMiniVisibility
import "Helpers/OwnedProcess.js" as OwnedProcess
import "Helpers/ShortcutChecks.js" as ShortcutChecks
import qs.Commons

ShellRoot {
  Window {
    width: 100
    height: 100
    visible: true
    SharedControlSteps {
      id: steps
      property var results: ({})

      function record(name) {
        return result => results = Object.assign({}, results, {
                                                   [name]: [result.success, result.exitCode, result.stdout.length, result.stderr.length]
                                                 });
      }
      function ended(name, start, expected) {
        return {
          name: name,
          act: start,
          until: () => JSON.stringify(results) === JSON.stringify(expected)
        };
      }
      // [checks, number of reports]
      function parse(json) {
        let reports = 0;
        const checks = ShortcutChecks.parseChecks(json, () => reports++);
        return [checks, reports];
      }
      Component.onCompleted: run([same("rows keep their order and text", () => parse('[{"command":"a b","icon":"x"},{"command":"c"}]'), [[
                                                                                                                                           {
                                                                                                                                             command: "a b",
                                                                                                                                             icon: "x"
                                                                                                                                           },
                                                                                                                                           {
                                                                                                                                             command: "c",
                                                                                                                                             icon: ""
                                                                                                                                           }
                                                                                                                                         ], 0]), same("an unfinished row is skipped, a broken one reported", () => parse('[{"command":""},null,[1],"text",{"command":"a"}]'), [[
                                                                                                                                                                                                                                                                                 {
                                                                                                                                                                                                                                                                                   command: "a",
                                                                                                                                                                                                                                                                                   icon: ""
                                                                                                                                                                                                                                                                                 }
                                                                                                                                                                                                                                                                               ], 3]), same("no saved text means no checks", () => [undefined, "", "[]"].map(parse),
                                                                                                                                                                                                                                                                               [[[], 0], [[], 0], [[], 0]]), same("text that is not a list is reported", () => ["{",
                                                                                                                                                                                                                                                                               "{}", "null"].map(parse), [[[], 1], [[], 1], [[], 1]]), same("the old idle flag still means idle", (
                                                                                                                                                                                                                                                                                                                                              ) => ["visible", "hidden",
                                                                                                                                                                                                                                                                                                                                              "transparent", "idle"].map(
                                                                                                                                                                                                                                                                                                                                                mode => MediaMiniVisibility.effectiveHideMode(
                                                                                                                                                                                                                                                                                                                                                          mode, true)),
                                                                                                                                                                                                                                                                                                                                              ["idle", "idle", "idle",
                                                                                                                                                                                                                                                                                                                                               "idle"]), same(
                                    "without it the mode stands", () => ["visible", "hidden", "transparent", "idle"].map(mode => MediaMiniVisibility.effectiveHideMode(mode, false)), ["visible", "hidden", "transparent", "idle"]), same("a new choice clears the old flag", () => {
                                      const saved = MediaMiniVisibility.hideModeChoice("visible");
                                      return [saved, MediaMiniVisibility.effectiveHideMode(saved.hideMode, saved.hideWhenIdle)];
                                    }, [
                                      {
                                        hideMode: "visible",
                                        hideWhenIdle: false
                                      },
                                      "visible"]), ended("a status-only command writes freely and keeps no output", () => OwnedProcess.runStatus(steps, ["sh", "-c", "seq 200000 && seq 200000 >&2"], record("status")), {
                                        status: [true, 0, 0, 0]
                                      }), ended("its exit code is reported", () => OwnedProcess.runStatus(steps, ["sh", "-c", "exit 3"], record("status")), {
                                        status: [false, 3, 0, 0]
                                      }), ended("other callers still get the output", () => OwnedProcess.run(steps, ["sh", "-c", "printf out; printf error >&2"], null, record("status")), {
                                        status: [true, 0, 3, 5]
                                      })])
    }
  }
}
