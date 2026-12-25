import QtQuick
import QtTest
import "../../../Helpers/PluginProfileMigration.js" as Migration

TestCase {
  name: "PluginProfileLeftovers"

  function test_withoutKeys() {
    const states = {
      "a:one": {
        enabled: true
      },
      two: {
        enabled: false
      }
    };
    compare(Migration.withoutKeys(states, ["a:one", "missing"]), {
              two: {
                enabled: false
              }
            });
    compare(Object.keys(states).length, 2);
  }

  function plan(texts, enabled = true) {
    return Migration.planV6({
                              states: {
                                "a:hot-corners": {
                                  enabled: enabled
                                }
                              },
                              core: {
                                topRight: "mine"
                              },
                              settings: {
                                "a:hot-corners": texts
                              }
                            });
  }

  function corners(command) {
    return JSON.stringify({
                            corners: {
                              TopLeft: command,
                              TopRight: command
                            }
                          });
  }

  function test_planV6_reads_the_copy_of_an_interrupted_move_last() {
    const both = ["a:hot-corners", ".flat-a:hot-corners"];
    const only = plan({
                        primary: null,
                        legacy: null,
                        moved: corners("copy")
                      });
    compare(only.corners, {
              topLeft: "copy"
            });
    compare(only.folders, both);
    compare(plan({
                   primary: null,
                   legacy: corners("folder"),
                   moved: corners("copy")
                 }).corners, {
              topLeft: "folder"
            });
    compare(plan({
                   moved: corners("copy")
                 }, false).corners, {});
  }

  function test_planV6_keeps_a_copy_it_cannot_understand() {
    const broken = plan({
                          primary: null,
                          legacy: null,
                          moved: "{"
                        });
    compare(broken.corners, {});
    compare(broken.folders, ["a:hot-corners"]);
    compare(broken.warnings.length, 1);
    compare(plan({
                   primary: null,
                   legacy: "{",
                   moved: corners("copy")
                 }).folders, ["a:hot-corners", ".flat-a:hot-corners"]);
  }

  function test_hotCornersMigrationKeys() {
    const states = {
      "b:hot-corners": {},
      "b:other": {}
    };
    compare(Migration.hotCornersMigrationKeys(states), ["b:hot-corners"]);
    compare(Migration.hotCornersMigrationKeys(states, [], ["b:hot-corners", "a:hot-corners", "a:other"]), ["a:hot-corners", "b:hot-corners"]);
    compare(Migration.hotCornersMigrationKeys(states, ["a:hot-corners"], ["a:hot-corners"]), ["b:hot-corners"]);
  }

  function test_planV6_imports_nothing_from_an_unregistered_folder() {
    const plan = Migration.planV6({
                                    states: {},
                                    installed: ["a:hot-corners"],
                                    settings: {
                                      "a:hot-corners": {
                                        primary: null,
                                        legacy: '{"corners": {"TopLeft": "orphan command"}}'
                                      }
                                    }
                                  });
    compare(plan.corners, {});
    compare(plan.removals, ["a:hot-corners"]);
    compare(plan.folders, ["a:hot-corners", ".flat-a:hot-corners"]);
    compare(plan.files, ["settings/plugins/a:hot-corners.json", "settings/plugins/a:hot-corners.config.json"]);
  }
}
