pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import qs.Commons
import qs.Services.Plugins
import qs.Services.UI
import qs.Widgets

FocusScope {
  id: root

  required property var source
  required property string screenName
  required property string filterText
  required property bool active
  required property bool allOutputs
  required property string appearance
  required property string hostId

  readonly property string pluginKey: source?.key ?? ""
  readonly property var runtime: Service.lifecycleFor(pluginKey)
  property Item _mounted: null
  readonly property var item: _mounted?.item ?? null
  readonly property string filterPlaceholder: item?.filterPlaceholder ?? ""
  readonly property bool failed: !!_mounted?.failed || (!runtime.selections?.wallpapers && !!Service.getPluginError(pluginKey))

  onActiveChanged: if (active)
                     forceActiveFocus()

  Repeater {
    id: revisions
    // Each mounted revision owns its API. Never rebind it underneath a view.
    model: root.active && root.runtime.selections?.wallpapers ? [root.runtime] : []
    onItemAdded: (_index, item) => root._mounted = item
    onItemRemoved: (_index, item) => {
      if (root._mounted === item)
        root._mounted = null;
    }

    delegate: FocusScope {
      id: mount
      required property var modelData
      anchors.fill: parent
      focus: true
      readonly property alias item: view.item
      readonly property bool failed: view.failed
      readonly property var _lifetime: ({
                                          alive: true
                                        })
      Component.onDestruction: _lifetime.alive = false

      PluginInstanceApi {
        id: api
        base: mount.modelData.api
        wallpaperOverride: PluginWallpaperApi {
          directory: WallpaperService.getMonitorDirectory(root.screenName) || Settings.defaultWallpapersDirectory
          currentRoute: api.base?.wallpaper?.currentRoute ?? null
          snapshotRoute: api.base?.wallpaper?.snapshotRoute ?? null
          downloadRoute: api.base?.wallpaper?.downloadRoute ?? null
          navigationRoute: mount.navigationCommand
          requestRoute: mount.requestWallpaper
          favoriteRoute: api.base?.wallpaper?.favoriteRoute ?? null
          favoritePaths: api.base?.wallpaper?.favoritePaths ?? []
          favoriteAppearance: root.appearance
          favoriteLinkedAppearances: Settings.data.wallpaper.linkLightAndDarkWallpapers
          setFavoriteRoute: mount.setFavorite
        }
      }

      Connections {
        target: api.base?.wallpaper ?? null
        function onChanged(screenName, path) {
          api.wallpaper.changed(screenName, path);
        }
        function onFavoritesChanged(path) {
          api.wallpaper.favoritesChanged(path);
        }
      }

      function ownsSelection() {
        // Repeater modelData may wrap a copy of the record. The plugin key and
        // generation identify the ready runtime even across that QML boundary.
        return _lifetime.alive && root.active && api.base && root.pluginKey === api.pluginId && Service.isPluginCurrent(api.pluginId, modelData.generation) && Service.canPresentPlugin(api.pluginId);
      }

      function requestWallpaper(path, target, settle) {
        const lifetime = _lifetime;
        return ownsSelection() && WallpaperSources.requestSelection(path, target, root.screenName, root.allOutputs, root.appearance, function settleCurrent(result) {
          if (lifetime.alive && ownsSelection() && typeof settle === "function")
            settle(result);
        });
      }

      function navigationCommand(event) {
        if (!ownsSelection() || PanelService.isKeybindRecording)
          return "";
        return Keybinds.pickerNavigationCommand(event, Settings.data.general.keybinds);
      }

      function setFavorite(path, on): bool {
        return ownsSelection() && WallpaperSources.setFavorite(path, on, root.screenName, root.allOutputs, root.appearance);
      }

      PluginWidgetLoader {
        id: view
        anchors.fill: parent
        focus: true
        entryPoint: "wallpapers"
        pluginEntry: PluginInstances.resolveEntry(api.pluginId, entryPoint, null, api)
        pluginContext: ({
                          screenName: root.screenName,
                          filterText: root.filterText,
                          active: root.active
                        })
        surfaceHostId: root.hostId
        surfaceHostKind: "wallpaper"
        onLoaded: {
          syncPluginContext();
          // Loader is a focus scope: opt its root into the scope so the
          // entry's own focused descendant receives the actual key event.
          const content = item as Item;
          if (content)
            content.focus = true;
        }
      }
    }
  }

  Loader {
    anchors.centerIn: parent
    width: Math.min(parent.width, implicitWidth)
    active: root.active && root.failed
    sourceComponent: NBox {
      implicitWidth: failureMessage.implicitWidth + Style.margin2L
      implicitHeight: failureMessage.implicitHeight + Style.margin2L

      RowLayout {
        id: failureMessage
        anchors.fill: parent
        anchors.margins: Style.marginL
        spacing: Style.marginM

        AtmoIcon {
          icon: "alert-triangle"
          color: AtmoColor.mError
          pointSize: Style.fontSizeL
        }

        NText {
          Layout.fillWidth: true
          text: I18n.tr("wallpaper.panel.source-load-failed", {
                          name: root.source?.name ?? ""
                        })
          elide: Text.ElideRight
        }
      }
    }
  }
}
