import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Modules.MainScreen
import qs.Scripts.dev.fixtures as LifecycleFixtures
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

ShellRoot {
  id: root
  readonly property string route: Quickshell.env("PHA_PRESENTATION_ROUTE")
  readonly property string kind: Quickshell.env("PHA_PRESENTATION_FAILURE")
  readonly property string pluginKey: "values-fixture"
  readonly property string widgetKey: "plugin:" + pluginKey
  readonly property var output: Quickshell.screens.find(screen => screen.name === Quickshell.env("PHA_ROUTE_SCREEN"))
  property var manifest: null
  property var receipt: null
  property int closedCount: 0
  property var failedPage: null
  property var selectedSession: null
  property string goodUrl: ""
  property int ticks: 0
  property string phase: "startup"

  FileView {
    id: manifestFile
    path: Settings.configDir + "plugins/values-fixture/1.0.0/manifest.json"
    blockLoading: true
  }

  PopupMenuWindow {
    id: host
    shellScreen: root.output
    visible: true
    NPluginSettingsPopup {
      id: generic
      parent: host.dialogParent
      onSettingsCompleted: result => root.receipt = result
      onPresentationClosed: root.closedCount++
    }
  }

  function check(condition, message) {
    if (!condition)
      throw new Error("SETTINGS_PRESENTATION_ASSERT: " + route + "/" + kind + " " + phase + ": " + message);
  }

  function begin() {
    manifestFile.waitForJob();
    manifest = JSON.parse(manifestFile.text());
    Registry.installedPlugins = {
      "values-fixture": manifest
    };
    phase = "opening-owner";
    Service._openSettingsOwner(pluginKey, function (owner) {
      check(!!owner, "native owner");
      var api = Service.createPluginAPI(pluginKey, manifest, owner, {}, {}, {});
      LifecycleFixtures.PluginLifecycleFixture.replace({
                                                         "values-fixture": {
                                                           api: api,
                                                           manifest: manifest
                                                         }
                                                       });
      if (kind === "missing")
        delete root.manifest.entryPoints;
      phase = "first-open";
    });
  }

  function openSettings() {
    if (route === "generic") {
      generic.openPluginSettings(manifest, "settings");
    } else {
      DesktopWidgetRegistry.openWidgetSettings(output, 0, widgetKey, {
                                                 id: widgetKey
                                               }, function () {
                                                 root.closedCount++;
                                               });
    }
  }

  function drive() {
    ticks++;
    if (phase === "startup" && Settings.isLoaded && output && PanelService.getPopupMenuWindow(output) === host) {
      begin();
    } else if (phase === "first-open") {
      phase = "initial-failure";
      ticks = 0;
      openSettings();
    } else if (phase === "initial-failure" && (closedCount > 0 || ticks > 30)) {
      if (route === "generic") {
        check(receipt?.status === "failed" && !generic.visible && !generic._editor && !generic.settingsPage, "failed initial open reports and releases selected editor without opening a blank popup");
        manifest.entryPoints = {
          settings: "Page.qml"
        };
      } else {
        check(!DesktopWidgetRegistry.currentSettingsDialog && Service.getPluginError(pluginKey)?.entryPoint === "desktopWidgetSettings", "failed initial open reports and releases the live dialog owner");
        manifest.entryPoints.desktopWidgetSettings = "DesktopPage.qml";
        Registry.installedPlugins = {
          "values-fixture": manifest
        };
      }
      check(closedCount === 1, "initial failure cleans up once");
      receipt = null;
      phase = "healthy-open";
      openSettings();
    } else if (phase === "healthy-open" && route === "generic" && generic.opened && generic.settingsPage) {
      check(generic.settingsPage.labelField.value === "shared", "immediate retry receives its native data");
      if (kind === "compile") {
        failedPage = generic.settingsPage;
        failedPage.labelControl.text = "retained-draft";
        failedPage.labelControl.editCommitted();
        selectedSession = generic.contentData.find(item => typeof item?.reloadRequested === "function");
        check(!!selectedSession, "actual popup session");
        goodUrl = selectedSession.settingsUrl;
        selectedSession.settingsUrl = goodUrl.replace("/Page.qml", "/Broken.qml");
        ticks = 0;
        phase = "failed-reload";
        selectedSession.reloadRequested();
      } else {
        generic.confirmDiscard();
        phase = "finish";
      }
    } else if (phase === "failed-reload" && (generic.pageReloadFailed || ticks > 30)) {
      check(generic.pageReloadFailed, "reload reports a terminal failure before the deadline");
      check(generic.visible && generic.settingsPage === failedPage && failedPage?.labelField?.value === "retained-draft" && generic.dirty, "failed reload retains the current page and its unsaved field");
      selectedSession.settingsUrl = goodUrl;
      check(!generic.requestClose() && generic.discardPending, "failed reload leaves normal dirty dismissal in charge");
      generic.confirmDiscard();
      phase = "finish";
    } else if (phase === "healthy-open" && route === "desktop" && DesktopWidgetRegistry.currentSettingsDialog?.opened) {
      const dialog = DesktopWidgetRegistry.currentSettingsDialog;
      dialog.settingsSaveCompleted.connect(result => root.receipt = result);
      check(dialog.queueSettings({
                                   x: 17
                                 }), "queue real native desktop edit");
      phase = "deny";
      permissions.command = ["chmod", "500", Settings.configDir + "settings"];
      permissions.running = true;
    } else if (phase === "failed-write" && receipt) {
      const dialog = DesktopWidgetRegistry.currentSettingsDialog;
      check(receipt.status === "failed" && dialog?.visible && dialog.saveFailed, "failed native write retains the desktop dialog");
      failedPage = dialog;
      phase = "restore";
      permissions.command = ["chmod", "700", Settings.configDir + "settings"];
      permissions.running = true;
    } else if (phase === "finish" && closedCount === 2) {
      check(route === "generic" || ((receipt?.status === "saved" || receipt?.status === "nothing_to_save") && !DesktopWidgetRegistry.currentSettingsDialog), "retry settles the native desktop editor exactly once");
      console.log("SETTINGS_PRESENTATION: PASS " + route + "/" + kind);
      Qt.exit(0);
    }
  }

  function fail(error) {
    console.error(String(error));
    Qt.exit(2);
  }

  Process {
    id: permissions
    onExited: code => {
      try {
        root.check(code === 0, "permission boundary");
        const dialog = DesktopWidgetRegistry.currentSettingsDialog;
        if (root.phase === "restore") {
          root.check(dialog === root.failedPage && dialog.visible, "native retry keeps the same dialog");
          root.receipt = null;
          root.phase = "finish";
        } else {
          root.phase = "failed-write";
        }
        dialog.saveAndClose();
      } catch (error) {
        root.fail(error);
      }
    }
  }
  Timer {
    interval: 50
    repeat: true
    running: true
    onTriggered: {
      try {
        root.drive();
      } catch (error) {
        root.fail(error);
      }
    }
  }
  Timer {
    interval: 20000
    running: true
    onTriggered: root.fail("SETTINGS_PRESENTATION_ASSERT: watchdog at " + root.phase)
  }
}
