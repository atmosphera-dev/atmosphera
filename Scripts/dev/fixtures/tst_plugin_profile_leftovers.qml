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

  function test_installFolders() {
    compare(Migration.installFolders([]), []);
    compare(Migration.installFolders(["a:one", "two"]), ["a:one", ".flat-a:one", "two", ".flat-two"]);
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
    compare(plan.files, ["settings/plugins/a:hot-corners.json", "settings/plugins/a:hot-corners.config.json"]);
  }
}
