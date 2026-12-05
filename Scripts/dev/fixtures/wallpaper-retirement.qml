import QtQuick
import Quickshell
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI

ShellRoot {
  id: root

  readonly property var retiredIds: ["parallax-wallpaper", "wallpaper-carousel", "wallcards"].concat(Quickshell.env("ATMOSPHERA_RETIREMENT_TEST_MANAGER") === "1" ? ["plugin-manager"] : [])
  property var notices: []
  property var managerNotices: []
  property int readyTicks: 0
  property var loadedAtStartup: null
  property var explicitLoads: ({})

  Item {
    id: container
  }

  Component.onCompleted: {
    Service.pluginContainer = container;
  }

  Connections {
    target: ToastService
    function onNotify(title, description, icon, type, duration, actionLabel, actionCallback) {
      const record = {
        description,
        type,
        actionLabel,
        actionable: typeof actionCallback === "function"
      };
      if (title === I18n.tr("toast.wallpaper-retired") || title === I18n.tr("toast.plugins-retired"))
        root.notices.push(record);
      if (description.includes("Plugin Manager has been retired"))
        root.managerNotices.push(record);
    }
  }

  Timer {
    interval: 100
    running: true
    repeat: true
    onTriggered: {
      if (!Service.pluginsFullyLoaded)
        return;
      // Give the durable settings callback and queued registry writer time
      // to finish even on the old shell, where no retirement signal exists.
      if (++root.readyTicks < 20 || !Settings.isLoaded)
        return;
      if (root.loadedAtStartup === null) {
        root.loadedAtStartup = Object.keys(Service.loadedPlugins);
        for (const id of root.retiredIds) {
          root.explicitLoads[id] = [];
          Service.loadPlugin(id, null, result => {
            root.explicitLoads[id].push({
                                          status: result?.status,
                                          code: result?.error?.code
                                        });
          });
        }
        return;
      }
      if (!root.retiredIds.every(id => root.explicitLoads[id].length > 0))
        return;
      // Feed the production browser projection after the startup fetch for
      // the deliberately empty source list. A nonretired control must survive.
      Service._catalogRows = root.retiredIds.concat(["mw-control"]).map(key => ({
        key,
        name: key
      }));
      const wallpaper = Settings.data.wallpaper;
      console.log("MW_RETIREMENT|" + JSON.stringify({
                                                      installed: Registry.getAllInstalledPluginIds(),
                                                      enabled: Registry.getEnabledPluginIds(),
                                                      loadedAtStartup: root.loadedAtStartup,
                                                      loaded: Object.keys(Service.loadedPlugins),
                                                      explicitLoads: root.explicitLoads,
                                                      errors: Object.keys(Service.pluginErrors),
                                                      browser: Service.availablePlugins.map(row => row.key),
                                                      notices: root.notices,
                                                      managerNotices: root.managerNotices,
                                                      receipt: wallpaper.retiredPlugins ?? [],
                                                      parallax: wallpaper.parallax ? {
                                                                                       enabled: wallpaper.parallax.enabled,
                                                                                       amount: wallpaper.parallax.amount,
                                                                                       duration: wallpaper.parallax.duration
                                                                                     } : null,
                                                      carousel: wallpaper.carousel ? {
                                                                                       itemWidth: wallpaper.carousel.itemWidth,
                                                                                       wallpaperDirectory: wallpaper.carousel.wallpaperDirectory
                                                                                     } : null
                                                    }));
      Qt.exit(0);
    }
  }
}
