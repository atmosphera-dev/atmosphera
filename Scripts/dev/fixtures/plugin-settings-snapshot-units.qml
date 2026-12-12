import QtQuick
import Quickshell
import qs.Commons
import qs.Scripts.dev.fixtures as Fixtures
import qs.Services.Plugins

ShellRoot {
  id: root

  readonly property string key: "snapshot-fixture"
  property bool started: false

  PluginSurfaceObservation {
    id: observation
    registry: Service._surfaceRegistry
    pluginKey: root.key
    entryPoint: "barWidget"
    hostId: "bar:fixture"
    hostKind: "bar"
    placement: ({
                  output: "fixture",
                  edge: "top",
                  section: "left",
                  index: 0
                })
    revisionId: "fixture"
    status: "instantiated"
  }

  Connections {
    target: Settings
    function onSettingsLoaded() {
      Qt.callLater(root.run);
    }
  }
  Connections {
    target: Registry
    function onPluginsChanged() {
      Qt.callLater(root.run);
    }
  }

  Component.onCompleted: Qt.callLater(run)
  Timer {
    interval: 15000
    running: true
    onTriggered: root.fail(new Error("snapshot fixture did not settle"))
  }

  function check(actual, expected, label) {
    if (actual !== expected)
      throw new Error(label + ": expected " + expected + ", got " + actual);
  }

  function fail(error) {
    console.error("SETTINGS_SNAPSHOT_UNITS_FAIL", error.message, error.stack);
    Qt.exit(1);
  }

  function request(selection) {
    return new Promise(resolve => Service.requestSettingsSnapshot(key, selection, resolve));
  }

  function checkMetrics() {
    const theme = Service.nativeTheme;
    check(theme.supportsBarMetricsForEdge, true, "native capability");
    check(theme.getBarHeightForScreen("fixture"), 31, "configured edge unchanged");
    check(theme.getCapsuleHeightForScreen("fixture"), 25, "configured capsule unchanged");
    check(theme.getBarHeightForScreen("fixture", "top"), 31, "top thickness");
    check(theme.getBarHeightForScreen("fixture", "left"), 33, "left thickness");
    check(theme.getCapsuleHeightForScreen("fixture", "left"), 27, "left capsule");
    check(Math.abs(theme.getBarFontSizeForScreen("fixture", "left") - 33 / 27 * 8 * 0.9) < 1e-9, true, "left font");
    check(Math.abs(theme.getBarFontSizeForScreen("fixture") - 31 / 25 * 8) < 1e-9, true, "configured font unchanged");
  }

  function checkSettings(result, placed) {
    check(result.status, "ok", "snapshot status");
    check(Object.keys(result).sort().join(","), "settings,status", "no handle in receipt");
    const values = result.settings;
    check(Object.isFrozen(values) && Object.isFrozen(values.record), true, "detached projection");
    check(values.record.label, "saved", "base record sibling retained");
    check(values.record.count, placed ? 14 : 9, "placed count overrides base");
    check(values.record.token, "example", "nested sensitive from shipped default only");
    check("unknown" in values.record, false, "unknown saved record member omitted");
    check(values.secret, "demo", "top-level sensitive from shipped default only");
    check("optionalSecret" in values, false, "sensitive without default omitted");
    check("optionalPublic" in values, false, "absent public field omitted");
    check(values.list.join(","), placed ? "3" : "1,2", "native list replacement");
    check(Object.keys(values.hiddenMap).join(","), "demoKey", "sensitive collection hides saved keys");
  }

  function run() {
    if (started || !Settings.isLoaded || !Registry.isPluginDownloaded(key))
      return;
    started = true;
    const manifest = Registry.getPluginManifest(key);
    request(null).then(unloaded => {
      check(Service.getPluginAPI(key), null, "unloaded read creates no runtime API");
      checkSettings(unloaded, false);
      return new Promise(resolve => Service._openSettingsOwner(key, resolve));
    }).then(owner => {
      const api = Service.createPluginAPI(key, manifest, owner, {}, {}, {});
      Fixtures.PluginLifecycleFixture.publish(key, {
                                                api
                                              });
      observation.mounted = true;
      return request(null);
    }).then(base => {
      checkSettings(base, false);
      return request(Service.pluginSurfaces(key)[0]);
    }).then(placed => {
      checkSettings(placed, true);
      check(Object.keys(PluginInstances._cache).length, 0, "query creates no placement API");
      const pending = request(Service.pluginSurfaces(key)[0]);
      observation.mounted = false;
      return pending;
    }).then(stale => {
      check(stale.status, "stale", "retired observation during read");
      check(stale.settings, null, "stale has no payload");
      return request({
                       kind: "bar",
                       list: "global",
                       section: "left",
                       index: 0
                     });
    }).then(unavailable => {
      check(unavailable.status, "unavailable", "raw store address refused");
      check(unavailable.settings, null, "invalid request has no payload");
      checkMetrics();
      console.info("SETTINGS_SNAPSHOT_UNITS_PASS");
      Qt.exit(0);
    }).catch(fail);
  }
}
