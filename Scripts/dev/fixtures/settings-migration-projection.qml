// Inert migration parity and real worker/file/restart witness. No shell effects
// are executed: their ordered descriptors are observed independently of saves.
import ConfigQml 1.0
import QtQuick
import Quickshell
import "../../../Commons/Migrations/SettingsMigrationSource.js" as MigrationSource
import qs.Commons as Main

ShellRoot {
  id: root
  readonly property var spec: JSON.parse(Quickshell.env("I5_MIGRATION_SPEC"))
  property var store: null
  readonly property var cfg: store ? store.values : null
  readonly property real scaleConsumer: store && store.ready ? cfg.general.scaleRatio : 0
  property var observedEffects: []
  property bool started: false

  function check(ok, label) {
    if (!ok)
      throw new Error("I5_MIGRATION_ASSERT: " + label);
  }
  function fail(error) {
    console.error(String(error));
    Qt.exit(2);
  }
  function copy(value) {
    return JSON.parse(JSON.stringify(value));
  }
  function merge(target, source) {
    Object.keys(source).forEach(function (key) {
      var value = source[key];
      if (value !== null && typeof value === "object" && !Array.isArray(value) && target[key] !== null && typeof target[key] === "object" && !Array.isArray(target[key]))
        merge(target[key], value);
      else
        Object.defineProperty(target, key, {
                                value: copy(value),
                                enumerable: true,
                                writable: true,
                                configurable: true
                              });
    });
    return target;
  }
  function canonical(value) {
    if (Array.isArray(value) || (value !== null && typeof value === "object" && typeof value.length === "number"))
      return "[" + Array.from(value).map(canonical).join(",") + "]";
    if (value !== null && typeof value === "object")
      return "{" + Object.keys(value).sort().map(function (key) {
        return JSON.stringify(key) + ":" + canonical(value[key]);
      }).join(",") + "}";
    return JSON.stringify(value);
  }
  function parity() {
    // eval is test-only. Production passes the standalone source string to
    // ConfigProjection, whose fresh worker engine supplies identity-tagged atoms.
    var transform = eval("(" + MigrationSource.transform + ")");
    var versions = [27, 28, 32, 33, 35, 36, 37, 38, 40, 42, 43, 44, 45, 46, 47, 48, 49, 50, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62];
    var effects = {
      36: "clear-emoji-usage",
      44: "create-legacy-pam",
      46: "remove-legacy-pam",
      47: "clear-network-stats",
      49: "clear-launcher-usage",
      56: "migrate-color-schemes"
    };
    var components = {};
    versions.forEach(function (version) {
      if (effects[version])
        return;
      var component = Qt.createComponent("./i5-migration-oracle/Migration" + version + ".qml");
      check(component.status === Component.Ready, "historical oracle component " + version + ": " + component.errorString());
      components[version] = component.createObject(root);
    });
    var logger = {
      i: function () {},
      d: function () {},
      w: function () {},
      e: function () {}
    };
    var wrapperComponent = Qt.createComponent("./i5-migration62.qml");
    check(wrapperComponent.status === Component.Ready, "shared-source Migration62 wrapper component");
    var wrapper = wrapperComponent.createObject(root);
    [["Del"], ["F9"], []].forEach(function (remove) {
      var raw = {
        general: {
          keybinds: {
            keyRemove: remove
          }
        }
      };
      var expected = copy(raw);
      var actual = copy(raw);
      check(components[62].migrate(expected, logger, raw), "independent original Migration62 oracle");
      check(wrapper.migrate(actual, logger, raw), "shared-source Migration62 wrapper result");
      check(canonical(actual) === canonical(expected), "shared-source Migration62 preserves default/custom/empty behavior");
    });
    wrapper.destroy();
    spec.cases.forEach(function (test) {
      var original = copy(test.raw);
      var raw = copy(original);
      var adapter = merge(copy(spec.defaults), raw);
      var expectedEffects = [];
      versions.forEach(function (version) {
        if ((original.settingsVersion || 0) >= version)
          return;
        if (effects[version])
          expectedEffects.push({
                                 effectId: "settings-migration-" + version,
                                 version: version,
                                 action: effects[version],
                                 arguments: {}
                               });
        else
          check(components[version].migrate(adapter, logger, raw), test.id + " oracle " + version);
      });
      // v63 follows the original v59 oracle and does not materialize an
      // inherited transition. Keep this expectation independent of the worker.
      var savedTransition = original.wallpaper && original.wallpaper.transitionType;
      if ((original.settingsVersion || 0) < 63 && (Array.isArray(savedTransition) || ((original.settingsVersion || 0) < 59 && typeof savedTransition === "string"))) {
        var prior = adapter.wallpaper.transitionType;
        if (!prior.length) {
          adapter.wallpaper.transitionType = ["none"];
        } else {
          var allowed = [];
          for (var i = 0; i < prior.length; ++i) {
            if (prior[i] === "none" || prior[i] === "fade")
              allowed.push(prior[i]);
          }
          adapter.wallpaper.transitionType = allowed.length > 0 ? allowed : ["fade"];
        }
      }
      adapter.settingsVersion = 64;
      var input = {
        raw: copy(original),
        source: {
          presence: "present"
        },
        defaults: copy(spec.defaults),
        lowerValues: copy(spec.defaults),
        values: merge(copy(spec.defaults), original),
        compatibilityRaw: copy(original),
        metadata: {}
      };
      var result = transform(input);
      var effective = merge(copy(spec.defaults), result.values);
      check(canonical(effective) === canonical(adapter), test.id + " historical effective parity\nactual=" + canonical(effective) + "\nexpected=" + canonical(adapter));
      check(canonical(result.compatibilityRaw) === canonical(raw), test.id + " raw-only parity");
      check(canonical(result.effects) === canonical(expectedEffects), test.id + " six ordered effects and version gaps");
      check(result.diagnostics.length === 0, test.id + " diagnostics");
      console.log("I5_MIGRATION_PARITY: " + test.id);
    });
    Object.keys(components).forEach(function (key) {
      components[key].destroy();
    });

    var atom = Object.freeze({
                               decimal: "18446744073709551615"
                             });
    var margin = Object.freeze({
                                 decimal: "0.5"
                               });
    var rawAtoms = JSON.parse('{"settingsVersion":37,"bar":{},"__proto__":{"constructor":false}}');
    rawAtoms.bar.marginVertical = margin;
    rawAtoms.unknown = atom;
    var atomValues = Object.create(null);
    atomValues.bar = {
      marginVertical: margin
    };
    atomValues.unknown = atom;
    atomValues["__proto__"] = rawAtoms["__proto__"];
    var atoms = transform({
                            raw: rawAtoms,
                            values: atomValues,
                            compatibilityRaw: rawAtoms,
                            source: {
                              presence: "present"
                            },
                            lowerValues: spec.defaults
                          });
    check(atoms.values.bar.marginVertical === 9 && atoms.values.unknown === atom && atoms.compatibilityRaw.unknown === atom, "numeric atom identity and explicit arithmetic");
    check(Object.prototype.hasOwnProperty.call(atoms.values, "__proto__") && atoms.values["__proto__"].constructor === false, "own opaque member preserved");
    var absent = transform({
                             raw: {},
                             values: {},
                             compatibilityRaw: {},
                             source: {
                               presence: "absent"
                             },
                             lowerValues: spec.defaults
                           });
    check(canonical(absent) === canonical({
                                            values: {},
                                            compatibilityRaw: {},
                                            effects: [],
                                            diagnostics: []
                                          }), "fresh absence is not v0 legacy");
    console.log("I5_MIGRATIONS: PARITY_PASS");
    Qt.exit(0);
  }
  function retiredEdge() {
    const transform = eval("(" + MigrationSource.transform + ")");
    for (const [id, path, version] of [["legacy", "wallpaper", 62], ["legacy", "wallpaper", 63], ["wallpaper", "", 0]]) {
      const setting = {
        transitionType: ["none"],
        transitionEdgeSmoothness: 0.07,
        futureField: {
          keep: true
        }
      };
      const raw = path ? {
                           settingsVersion: version,
                           wallpaper: setting
                         } : setting;
      const result = transform({
                                 source: {
                                   presence: "present",
                                   sourceId: id
                                 },
                                 raw: raw,
                                 values: copy(raw),
                                 compatibilityRaw: copy(raw),
                                 defaults: spec.defaults
                               });
      for (const projected of [result.values, result.compatibilityRaw]) {
        const wallpaper = path ? projected[path] : projected;
        check(!Object.prototype.hasOwnProperty.call(wallpaper, "transitionEdgeSmoothness"), id + " v" + version + " still projects retired edge setting");
        check(wallpaper.futureField.keep, id + " dropped an unrelated unknown field");
      }
      check(setting.transitionEdgeSmoothness === 0.07, id + " changed original data");
    }
    check(!Object.prototype.hasOwnProperty.call(spec.defaults.wallpaper, "transitionEdgeSmoothness"), "defaults still contain retired edge setting");
    console.log("I5_MIGRATIONS: EDGE_PASS");
    Qt.exit(0);
  }
  function splitEdgeScrolling() {
    const transform = eval("(" + MigrationSource.transform + ")");
    for (const id of ["legacy", "bar"]) {
      for (const previous of [true, false]) {
        const bar = {
          edgeScrolling: previous,
          edgeScrollHoldMs: 710
        };
        const raw = id === "legacy" ? {
                                        settingsVersion: 63,
                                        bar: bar
                                      } : bar;
        const source = {
          presence: "present",
          sourceId: id
        };
        const result = transform({
                                   source: source,
                                   raw: raw,
                                   values: copy(raw),
                                   compatibilityRaw: copy(raw)
                                 });
        const projected = id === "legacy" ? result.values.bar : result.values;
        const compatible = id === "legacy" ? result.compatibilityRaw.bar : result.compatibilityRaw;
        check(projected.edgeScrollingColumns === previous && projected.edgeScrollingWorkspaces === previous, id + " did not copy " + previous + " to both axes");
        check(!Object.prototype.hasOwnProperty.call(projected, "edgeScrolling"), id + " still projects old value");
        check(!Object.prototype.hasOwnProperty.call(compatible, "edgeScrolling"), id + " still exposes old compatibility key");
        check(projected.edgeScrollHoldMs === 710 && bar.edgeScrolling === previous, id + " changed hold time or authored data");
        const rerun = transform({
                                  source: source,
                                  raw: copy(result.values),
                                  values: copy(result.values),
                                  compatibilityRaw: copy(result.compatibilityRaw)
                                });
        check(canonical(rerun) === canonical(result), id + " split projection is not idempotent");
      }
    }
    console.log("I5_MIGRATIONS: EDGE_SCROLL_SPLIT_PASS");
    Qt.exit(0);
  }
  function verify() {
    Object.keys(spec.expected).forEach(function (path) {
      var value = cfg;
      path.split(".").forEach(function (key) {
        value = value[key];
      });
      check(canonical(value) === canonical(spec.expected[path]), "worker consumer " + path + ": " + canonical(value));
    });
    check(cfg.settingsVersion === 64, "compatibility version is not durable schema version");
  }
  function ready() {
    if (!store || !store.ready || started)
      return;
    started = true;
    try {
      verify();
      check(canonical(observedEffects) === canonical(spec.effects), "worker effect order/count");
      if (spec.restart) {
        check(scaleConsumer === 1.41, "separate cold persisted consumer");
        console.log("I5_MIGRATIONS: RESTART_PASS");
        store.close(function (result) {
          try {
            root.check(result.status === "nothing_to_save", "restart has no startup choices");
            Qt.exit(0);
          } catch (error) {
            root.fail(error);
          }
        });
      } else {
        // Unchanged reload must not redeliver process effects or create choices.
        store.reload(function (result) {
          try {
            root.check(result.status === "reloaded", "worker reload");
            root.verify();
            root.check(canonical(observedEffects) === canonical(spec.effects), "effects deduplicated on unchanged reload");
            root.cfg.general.scaleRatio = 1.41;
            store.save(function (saved) {
              try {
                root.check(saved.status === "saved", "acknowledged sparse publication");
                root.check(scaleConsumer === 1.41, "actual edit consumer");
                console.log("I5_MIGRATION_RECEIPT: " + JSON.stringify(saved));
                store.close(function (closed) {
                  try {
                    root.check(closed.status === "nothing_to_save", "closed without additional choices");
                    console.log("I5_MIGRATIONS: SAVED_PASS");
                    Qt.exit(0);
                  } catch (error) {
                    root.fail(error);
                  }
                });
              } catch (error) {
                root.fail(error);
              }
            });
          } catch (error) {
            root.fail(error);
          }
        });
      }
    } catch (error) {
      fail(error);
    }
  }
  Main.SettingsSources {
    id: routes
    settingsFile: root.spec.directory + "/settings.json"
    overridesDirectory: root.spec.directory + "/settings"
  }
  Component {
    id: productionStoreComponent
    Main.SettingsStore {
      legacyFile: root.spec.directory + "/settings.json"
      overridesDirectory: root.spec.directory + "/settings"
      evidencePath: root.spec.directory + "/evidence"
      homeDirectory: "/inert/home"
      defaultFont: "Test Sans"
      fixedFont: "Test Mono"
      autoSave: false
      onProjectionEffects: function (event) {
        root.observedEffects = root.observedEffects.concat(event.effects);
      }
      onReadyChanged: Qt.callLater(root.ready)
      onStatusChanged: {
        if (status === ConfigStore.Error)
          root.fail("worker initialization: " + error);
      }
    }
  }
  Component {
    id: storeComponent
    ConfigStore {
      autoSave: false
      evidenceDirectory: root.spec.directory + "/evidence"
      schema: Main.SettingsSchema {
        homeDirectory: "/inert/home"
        defaultFont: "Test Sans"
        fixedFont: "Test Mono"
      }
      sources: routes.sources
      projections: [
        ConfigProjection {
          projectionId: "historical-settings"
          sourceIds: ["legacy"]
          transform: MigrationSource.transform
        },
        ConfigProjection {
          projectionId: "test-worker-raw-contract"
          sourceIds: ["legacy"]
          transform: `function(input) {
            if (input.source.presence === "present") {
              [input.raw, input.values, input.compatibilityRaw].forEach(function(value) {
                if (!Object.isFrozen(value.wide) || value.wide.decimal !== "18446744073709551615"
                    || !Object.prototype.hasOwnProperty.call(value, "__proto__")
                    || value.__proto__.constructor !== false)
                  throw new Error("worker atom/opaque contract");
              });
              if (Number(input.raw.settingsVersion.decimal) < 55 && input.raw.controlCenter
                  && Object.prototype.hasOwnProperty.call(input.raw.controlCenter, "openAtMouseOnBarRightClick")) {
                var original = input.raw.bar && input.raw.bar.rightClickFollowMouse !== undefined
                    ? input.raw.bar.rightClickFollowMouse : input.lowerValues.bar.rightClickFollowMouse;
                if (input.values.bar.rightClickFollowMouse !== original
                    || input.compatibilityRaw.bar.rightClickFollowMouse !== input.raw.controlCenter.openAtMouseOnBarRightClick
                    || Object.prototype.hasOwnProperty.call(input.compatibilityRaw.controlCenter, "openAtMouseOnBarRightClick"))
                  throw new Error("worker raw-only 55 contract");
              }
            }
            return {values: input.values, compatibilityRaw: input.compatibilityRaw, effects: [], diagnostics: []};
          }`
        }
      ]
      onProjectionEffects: function (event) {
        root.observedEffects = root.observedEffects.concat(event.effects);
      }
      onReadyChanged: Qt.callLater(root.ready)
      onStatusChanged: {
        if (status === ConfigStore.Error)
          root.fail("worker initialization: " + error);
      }
    }
  }
  Component.onCompleted: {
    Qt.callLater(function () {
      try {
        if (spec.splitEdgeScrolling)
          splitEdgeScrolling();
        else if (spec.retiredEdge)
          retiredEdge();
        else if (spec.parity)
          parity();
        else {
          store = (spec.productionStore ? productionStoreComponent : storeComponent).createObject(root);
          ready();
        }
      } catch (error) {
        fail(error);
      }
    });
  }
  Timer {
    interval: 25000
    running: true
    onTriggered: root.fail("migration watchdog")
  }
}
