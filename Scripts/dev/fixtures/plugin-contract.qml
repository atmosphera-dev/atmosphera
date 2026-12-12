// Unit fixture: plugin contract table and root-declaration scanner.
// Run in a private guest copy by plugin-contract-regression.py, which sets
// PLUGIN_CONTRACT_SAMPLE to plugin-contract-sample.qml next to this file.
import QtQuick
import Quickshell
import Quickshell.Io
import "../../../Helpers/QmlRootDeclarations.js" as RootDeclarations
import "../../../Services/Plugins/PluginContract.js" as PluginContract
import "../../../Services/Plugins/PluginLifecycle.js" as Lifecycle

Item {
  id: probe

  function emit(name, output) {
    console.log("PLUGIN_CONTRACT|" + JSON.stringify({
                                                      "case": name,
                                                      "output": output
                                                    }));
  }

  function rootCases() {
    return {
      "root:simple": `pragma ComponentBehavior: Bound
import QtQuick
Item {
  property int a: 1
  property string b
}`,
      "root:modifiers": `import QtQuick
Item {
  default property list<Item> kids: []
  required property var req
  readonly property int ro: 2
  required readonly property var combo: 3
  property var plain
  required sized
}`,
      "root:typed": `import QtQuick
import Quickshell.Io
Item {
  property list<var> items: []
  property Quickshell.Io.Process proc: null
  property ShellScreen screen
  property list<list<int>> grid: []
}`,
      "root:alias": `import QtQuick
Item {
  property alias label: text.text
  property alias inner: text
  Text { id: text }
}`,
      "root:nested-child": `import QtQuick
Item {
  property var outer: 1
  Item {
    property var screen
    Item { property var deeper }
  }
}`,
      "root:strings-comments": `import QtQuick
Item {
  // property var commentLine
  /* property var commentBlock
     property var commentBlock2 */
  property string s1: "property var inDouble"
  property string s2: 'property var inSingle'
  property string s3: \x60property var inTemplate\x60
  property string s4: "escaped \\" quote property var inEscape"
  property string s5: "}"
  property int n1: 1 // property var trailing
}`,
      "root:function-body": `import QtQuick
Item {
  property var a: 1
  function f(x) {
    const o = { property: 1 }
    if (x) {
      property var inBody: 3
      return "property var inString"
    }
    return 0
  }
  property var b
}`,
      "root:multiline-value": `import QtQuick
Item {
  property var cfg: {
    "property": 1,
    "inner": { property var deep: 2 }
  }
  property var after: 1
}`,
      "root:regex-literal": `import QtQuick
Item {
  property var rx: /[{}"]/
  property var after2: /\\/{/.source
  property var tail: 1
}`,
      "root:dotted-root": `import QtQuick
QtQuick.Item {
  property var screen
}`,
      "root:empty": `import QtQuick
Item {
  Item { property var nested }
}`,
      "root:multiline-declaration": `import QtQuick
Item {
  required property var
    pluginApi
}`,
      "root:declaration-comments": `import QtQuick
Item {
  required /* modifier */ property var // name follows
    /* comment containing } and property var fake */ pluginApi
  readonly
  property /* type follows */ list <
    QtQuick /* qualifier */ . Item
  > /* name follows */ items: []
  required /* inherited */ screen;
}`,
      "root:not-declarations": `import QtQuick
Item {
  property string quoted: "required property var pluginApi }"
  property string templated: \x60\${\x60nested\x60}
    required property var pluginApi\x60
  // required property var pluginApi
  Item {
    required property var
      pluginApi
  }
  function context() {
    return "required property var pluginApi";
  }
}`
    };
  }

  function runAll(sampleText) {
    emit("entryPoints", PluginContract.entryPoints());
    const entryPoints = PluginContract.entryPoints();
    for (let i = 0; i < entryPoints.length; i++)
      emit("contract:" + entryPoints[i], PluginContract.contextNames(entryPoints[i]));
    emit("contract:unknown", PluginContract.contextNames("nope"));
    emit("contract:constructor", PluginContract.contextNames("constructor"));
    testWallpaperInitialProperties();
    testPlacementReadiness();
    testLifecycle();

    const cases = rootCases();
    const names = Object.keys(cases);
    for (let i = 0; i < names.length; i++)
      emit(names[i], RootDeclarations.rootPropertyNames(cases[names[i]]));
    emit("root:real-file", RootDeclarations.rootPropertyNames(sampleText));
    console.log("PLUGIN_CONTRACT_DONE");
    finish.start();
  }

  function testPlacementReadiness() {
    const api = {
      placement: {},
      settingsReady: false
    };
    emit("placement:no-api", PluginContract.placementReady(null));
    emit("placement:unplaced", PluginContract.placementReady({}));
    emit("placement:pending", PluginContract.placementReady(api));
    api.settingsReady = true;
    emit("placement:ready", PluginContract.placementReady(api));
    api.settingsReady = false;
    emit("placement:retired", PluginContract.placementReady(api));
  }

  function testLifecycle() {
    const a = Lifecycle.transition(null, {
                                     type: "begin",
                                     generation: 1
                                   });
    const component = {};
    const runtime = {
      api: {
        pluginDir: "A"
      }
    };
    const supply = {
      type: "ready",
      generation: 1,
      runtime,
      directory: "A",
      selections: {
        barWidget: {
          component,
          revisionId: "A"
        }
      }
    };
    const ready = Lifecycle.transition(a, supply);
    const retiring = Lifecycle.transition(ready, {
                                            type: "retire",
                                            generation: 1
                                          });
    const absent = Lifecycle.transition(retiring, {
                                          type: "release",
                                          generation: 1
                                        });
    const b = Lifecycle.transition(absent, {
                                     type: "begin",
                                     generation: 2
                                   });
    const result = Lifecycle.resolve(ready, {
                                       generation: 1,
                                       entryPoint: "barWidget"
                                     });
    emit("lifecycle:publication", a.phase === "loading" && ready.phase === "ready" && retiring.phase === "retiring" && absent.phase === "absent" && b.phase === "loading" && result.api === runtime.api && result.directory === "A" && result.selection.component === component);
    emit("lifecycle:boundaries", Lifecycle.resolve(a) === null && Lifecycle.resolve(retiring) === null && Lifecycle.resolve(absent) === null && Lifecycle.resolve(ready, {
                                                                                                                                                                    generation: 2
                                                                                                                                                                  }) === null && Lifecycle.resolve(ready, {
                                                                                                                                                                                                     entryPoint: "desktopWidget"
                                                                                                                                                                                                   }) === null && Lifecycle.isCurrent(ready, 1) && !Lifecycle.isCurrent(retiring, 1));
    emit("lifecycle:refused", Lifecycle.transition(a, {
                                                     type: "begin",
                                                     generation: 2
                                                   }) === null && Lifecycle.transition(b, supply) === null && Lifecycle.transition(a, Object.assign({}, supply, {
                                                                                                                                                      directory: "B"
                                                                                                                                                    })) === null && Lifecycle.transition(a, Object.assign({}, supply, {
                                                                                                                                                                                                            selections: {
                                                                                                                                                                                                              barWidget: {
                                                                                                                                                                                                                component,
                                                                                                                                                                                                                revisionId: "B"
                                                                                                                                                                                                              }
                                                                                                                                                                                                            }
                                                                                                                                                                                                          })) === null && Lifecycle.transition(ready, {
                                                                                                                                                                                                                                                 type: "release",
                                                                                                                                                                                                                                                 generation: 1
                                                                                                                                                                                                                                               }) === null);
    const failed = Lifecycle.transition(b, {
                                          type: "fail",
                                          generation: 2,
                                          error: "load"
                                        });
    const c = Lifecycle.transition(failed, {
                                     type: "begin",
                                     generation: 3
                                   });
    const cancelled = Lifecycle.transition(c, {
                                             type: "cancel",
                                             generation: 3
                                           });
    emit("lifecycle:recovery", failed.phase === "failed" && failed.error === "load" && Lifecycle.resolve(failed) === null && cancelled.phase === "absent" && Lifecycle.transition(cancelled, Object.assign({}, supply, {
                                                                                                                                                                                                             generation: 3
                                                                                                                                                                                                           })) === null && Lifecycle.transition(cancelled, {
                                                                                                                                                                                                                                                  type: "begin",
                                                                                                                                                                                                                                                  generation: 3
                                                                                                                                                                                                                                                }) === null);
    const loaded = Lifecycle.loadedView({
                                          a: ready,
                                          b: failed,
                                          c: cancelled,
                                          d: retiring
                                        });
    emit("lifecycle:compatibility", Object.keys(loaded).join() === "a" && loaded.a === runtime && Object.isFrozen(loaded));
  }

  function testWallpaperInitialProperties() {
    const api = {
      "theme": {}
    };
    const context = {
      "screenName": "DP-1",
      "filterText": "forest",
      "active": true,
      "unrelated": "ignore"
    };
    emit("initial:wallpapers", PluginContract.initialProperties("wallpapers", api, context, Object.keys(context)));
    emit("initial:wallpapers-omitted", PluginContract.initialProperties("wallpapers", api, context, ["filterText"]));
  }

  FileView {
    id: sample
    path: Quickshell.env("PLUGIN_CONTRACT_SAMPLE") || ""
    onLoaded: probe.runAll(sample.text())
    onLoadFailed: function (error) {
      console.log("PLUGIN_CONTRACT_ERROR|sample load failed: " + error);
      Qt.exit(3);
    }
  }

  Timer {
    id: finish
    interval: 100
    onTriggered: Qt.exit(0)
  }

  Timer {
    interval: 15000
    running: true
    onTriggered: Qt.exit(2)
  }
}
