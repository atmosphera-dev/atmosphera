import QtQuick
import Quickshell
import qs.Commons
import qs.Scripts.dev.fixtures as LifecycleFixtures
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root

  readonly property string mode: Quickshell.env("M7_PROFILE_CASE")
  readonly property string image: Quickshell.env("M7_PROFILE_IMAGE")
  readonly property string pluginId: "shell-profiles"
  readonly property string pluginDir: Quickshell.env("M7_PROFILE_PLUGIN")
  readonly property color paletteConsumer: AtmoColor.mPrimary
  property var api: null
  property var profile: null
  property int delivered: 0
  property int completed: 0
  property bool started: false
  property bool applying: false
  property bool sawRegistry: false
  property bool sawWallpaper: false
  property var replacement: null

  function check(condition, label): void {
    if (!condition)
      throw new Error(label);
  }

  function fail(error): void {
    console.error("PROFILE_THEME_RELOAD_ASSERT " + String(error));
    Qt.exit(2);
  }

  function pass(): void {
    console.log("PROFILE_THEME_RELOAD_PASS " + mode);
    Qt.exit(0);
  }

  function assertNotAdvanced(): void {
    check(!Registry.isPluginEnabled(pluginId) && !sawRegistry && !sawWallpaper, "registry/wallpaper consumers unchanged");
    check(api.pluginSettings.lastAppliedProfile === "previous", "last applied unchanged");
  }

  function sentinel(receipt): void {
    try {
      check(receipt.status === "reloaded", "native queue drained successfully");
      check(delivered === 0 && completed === 0, "retired receipt and apply callback inert");
      assertNotAdvanced();
      pass();
    } catch (error) {
      fail(error);
    }
  }

  function stagingSentinel(receipt): void {
    try {
      check(receipt.status === "reloaded", "native queue drained during staging");
      Service._finishPluginReplacement(pluginId, replacement, {
                                         status: "unchanged",
                                         version: api.manifest.version
                                       });
      check(Service.getPluginAPI(pluginId) === api && Service.canPresentPlugin(pluginId), "staging ended without replacing the revision");
      check(delivered === 1, "admitted apply lost its palette receipt during staging");
    } catch (error) {
      fail(error);
    }
  }

  function applyComplete(ok, message, result): void {
    try {
      ++completed;
      check(completed === 1 && Settings.data.bar.position === "bottom", "real settings consumer applied before completion");
      if (mode === "failed-load") {
        check(!ok && message === "profile-colors-reload" && result.outcomes.colors?.error?.code === "colors-load", "actual rejected palette receipt");
        check(delivered === 1 && String(paletteConsumer) === "#abcdef", "last good palette retained");
        assertNotAdvanced();
      } else {
        if (!ok && message === "profile-colors-reload" && typeof api.requestProfileThemeReload !== "function") {
          assertNotAdvanced();
          console.log("PROFILE_THEME_RELOAD_RED missing native request after settings reload");
          Qt.exit(1);
          return;
        }
        check((mode === "apply" || mode === "staging") && ok, "actual apply completion: " + message);
        check(delivered === 1 && sawRegistry && sawWallpaper, "palette -> registry -> wallpaper -> completion");
        check(result.outcomes.settings.status === "current" && result.outcomes.colors.status === "reloaded" && result.outcomes.registry.status === "reloaded" && result.outcomes.wallpapers.status === "changed", "independent owners acknowledged apply");
        check(profile.lastAppliedProfile === "saved" && api.pluginSettings.lastAppliedProfile === "saved", "last-applied advanced after acknowledged save");
      }
      pass();
    } catch (error) {
      fail(error);
    }
  }

  function apply(initial): void {
    try {
      check(initial.status === "reloaded" && String(paletteConsumer) === "#abcdef", "distinct initial palette consumer");
      check(Settings.data.bar.position === "top" && !Registry.isPluginEnabled(pluginId), "distinct initial settings/registry consumers");
      applying = true;
      profile.applyProfile("saved", true, applyComplete);
    } catch (error) {
      fail(error);
    }
  }

  function begin(): void {
    if (started || !Settings.isLoaded || !Settings.directoriesCreated)
      return;
    started = true;
    Service._openSettingsOwner(pluginId, function (owner) {
      try {
        root.check(owner !== null, "real settings owner");
        const manifest = JSON.parse(Quickshell.env("M7_PROFILE_MANIFEST"));
        root.api = Service.createPluginAPI(root.pluginId, manifest, owner, {}, {}, {}, I18n.langCode, root.pluginDir);
        LifecycleFixtures.PluginLifecycleFixture.publish(root.pluginId, {
                                                           api: root.api
                                                         });
        const component = Qt.createComponent("file://" + root.api.pluginDir + "/" + manifest.entryPoints.main);
        root.check(component.status === Component.Ready, "real Main: " + component.errorString());
        root.profile = component.createObject(root, {
                                                pluginApi: root.api
                                              });
        root.check(root.profile !== null, "real Main created");
        root.profile.m7ReloadDelivered.connect(root.reloadDelivered);
        root.profile.m7ReloadAdmitted.connect(root.reloadAdmitted);
        AtmoColor.reloadFromDisk(root.apply);
      } catch (error) {
        root.fail(error);
      }
    }, pluginDir);
  }

  function reloadDelivered(): void {
    ++delivered;
  }

  function reloadAdmitted(): void {
    if (mode === "staging") {
      try {
        // Hold the native pre-retirement state until the queued reload settles.
        replacement = {
          kind: "reload",
          phase: "prepare",
          name: pluginId
        };
        Service._pluginReplacements[pluginId] = replacement;
        check(Service.getPluginAPI(pluginId) === api && !Service.canPresentPlugin(pluginId), "staging suspends requests without retiring the revision");
        check(!api.requestProfileThemeReload(root.fail), "new request refused while staging");
        AtmoColor.reloadFromDisk(root.stagingSentinel);
      } catch (error) {
        fail(error);
      }
      return;
    }
    if (mode !== "retired")
      return;
    // Invalidate the actual native revision while its palette read is queued.
    LifecycleFixtures.PluginLifecycleFixture.remove(pluginId);
    AtmoColor.reloadFromDisk(root.sentinel);
  }

  Connections {
    target: Registry
    function onPluginStatesChanged(): void {
      if (!root.applying || !Registry.isPluginEnabled(root.pluginId))
        return;
      try {
        root.check(String(root.paletteConsumer) === "#123456" && root.delivered === 1, "consumer observes target palette before registry reload");
        root.sawRegistry = true;
      } catch (error) {
        root.fail(error);
      }
    }
  }

  Connections {
    target: WallpaperService
    function onWallpaperChanged(screenName, path): void {
      if (!root.applying || path !== root.image)
        return;
      try {
        root.check(screenName === "Virtual-1" && root.sawRegistry && Registry.isPluginEnabled(root.pluginId), "live registry precedes wallpaper notification");
        root.sawWallpaper = true;
      } catch (error) {
        root.fail(error);
      }
    }
  }

  Timer {
    interval: 10
    repeat: true
    running: !root.started
    onTriggered: root.begin()
  }
  Timer {
    interval: 25000
    running: true
    onTriggered: root.fail("awaited native receipts timed out")
  }
}
