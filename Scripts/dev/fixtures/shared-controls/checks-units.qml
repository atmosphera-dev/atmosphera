import QtQuick
import QtQuick.Window
import Quickshell
import "Helpers/MediaMiniVisibility.js" as MediaMiniVisibility
import "Helpers/ShortcutChecks.js" as ShortcutChecks
import qs.Commons

ShellRoot {
  Window {
    width: 100
    height: 100
    visible: true
    SharedControlSteps {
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
                                      "visible"])])
    }
  }
}
