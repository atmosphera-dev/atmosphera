import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Plugins
import qs.Services.Theming

ShellRoot {
  id: root

  readonly property string scenario: Quickshell.env("M8_THEME_CASE")
  property string phase: "setup"
  property IslandPluginTheme provider: null
  property var retiredSource: null
  property bool folderSafe: false

  SettingsBootstrap {}

  Item {
    PluginSurfaceHost {
      id: host
      pluginKey: "theme-test"
      entryPoint: "barWidget"
      hostId: root.scenario
      width: 100
      height: 23
      themePalette: root.provider?.values
      themeStyleValues: root.provider?.values
    }
  }

  Component {
    id: providerFactory
    IslandPluginTheme {
      palette: Object.assign({}, _defaultPalette, {
                               mPrimary: Qt.color("#123456")
                             })
      styleValues: Object.assign({}, _defaultStyle, {
                                   marginM: 42
                                 })
    }
  }

  function check(ok, message) {
    if (!ok) {
      console.error("M8_THEME_ASSERT|" + message);
      phase = "done";
      Qt.exit(1);
    }
    return ok;
  }

  function pass() {
    console.info("M8_THEME_PASS|" + scenario);
    phase = "done";
    Qt.quit();
  }

  function consumerMatches(color, margin) {
    const item = host._serving?.contentItem;
    return item?.color === Qt.color(color) && item?.width === margin;
  }

  function consumerApi(item): PluginSurfaceApi {
    return item.pluginApi as PluginSurfaceApi;
  }

  function advance() {
    if (phase === "setup" && Registry.getPluginManifest("theme-test")) {
      provider = providerFactory.createObject(root);
      phase = "mount";
      check(host.requestRevision({
                                   root: Quickshell.env("M8_THEME_PAYLOAD"),
                                   revisionId: scenario
                                 }, function acknowledgeFolder() {
                                   root.folderSafe = true;
                                 }), "preview request admitted");
    } else if (phase === "mount" && host.status === "loaded") {
      if (!check(consumerMatches("#123456", 42), "mounted consumer reads live palette and style"))
        return;
      phase = "waiting";
      if (scenario === "retire") {
        const api = consumerApi(host._serving.contentItem);
        const mountedTheme = api.theme;
        retiredSource = host._themeSource;
        host.release();
        const detachedTheme = api.theme;
        if (!check(detachedTheme && detachedTheme !== mountedTheme && detachedTheme.mPrimary === Qt.color("#a8c7fa") && detachedTheme.marginM === 9 && detachedTheme.barHeight === 23, "retiring facade switches to its own neutral theme with local bar metrics"))
          return;
        if (!check(api.readTheme(null) === detachedTheme && api.readTheme({
                                                                            values: undefined
                                                                          }) === detachedTheme, "facade reader treats a missing projection and a missing values object alike"))
          return;
        check(!host._themeSource && retiredSource?.palette === null && retiredSource?.styleValues === null, "last retirement detaches providers before destroying the source");
      } else if (scenario === "provider-first") {
        provider.destroy();
      } else {
        pass();
      }
    } else if (phase === "waiting" && scenario === "retire" && folderSafe) {
      if (check(!retiredSource && !host._serving && !!provider, "retired projection is destroyed while provider and host are alive"))
        pass();
    } else if (phase === "waiting" && scenario === "provider-first" && !provider) {
      if (check(consumerMatches("#a8c7fa", 9), "mounted consumer reads neutral palette and style after provider is destroyed"))
        pass();
    }
  }

  Timer {
    interval: 20
    running: true
    repeat: true
    onTriggered: root.advance()
  }
}
